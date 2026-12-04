#!/usr/bin/env python3
"""Recompute one claim from its data slice (default) or from the raw source files.

    python reproduce.py                 # recompute from slice.csv, compare with claim.json
    python reproduce.py --from-raw      # rebuild slice.csv from raw files first (IMD claims)
    python reproduce.py --from-raw --raw-dir /path/to/data   # reuse local raw files

Requires: numpy, pandas, scipy. Exit code 0 = every value matches the claim.
This file is standalone on purpose: it does not import the app's code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import gamma as gamma_dist
from scipy.stats import genextreme, norm

HERE = Path(__file__).resolve().parent


def _ridge(x, y, lams):
    def std(x):
        mu, sd = x.mean(0), x.std(0)
        return mu, np.where(sd > 0, sd, 1.0)
    mu, sd = std(x)
    z, yc, n = (x - mu) / sd, y - y.mean(), x.shape[0]
    best, be = lams[0], np.inf
    for lam in lams:
        a = np.linalg.solve(z.T @ z + lam * np.eye(z.shape[1]), z.T)
        h = np.diag(z @ a) + 1.0 / n
        e = np.mean(((yc - z @ (a @ yc)) / (1 - h)) ** 2)
        if e < be - 1e-12:
            best, be = lam, e
    b = np.linalg.solve(z.T @ z + best * np.eye(z.shape[1]), z.T @ yc)
    return lambda xn: y.mean() + ((xn - mu) / sd) @ b


def _fx(df, tr):
    pm = df.pre_mm[tr].mean()
    pre = np.clip(100 * (df.pre_mm - pm) / pm, -100, 300) if pm > 0 else 0 * df.pre_mm
    return np.column_stack([df.oni_mam, df.oni_tend, df.dmi_mam, pre]).astype(float)


def ridge_forecast(df, prm):
    ty, lams = prm["target_year"], tuple(prm["lambdas"])
    df = df.sort_values("year").reset_index(drop=True)
    need = ["oni_mam", "oni_tend", "dmi_mam", "pre_mm", "jjas_total_mm"]
    h = df[(df.year >= prm["train_start"]) & (df.year < ty)].dropna(subset=need)
    h = h.reset_index(drop=True)
    y = h.jjas_total_mm.to_numpy(float)
    pm, cm, ob, hits = [], [], [], []
    for i in range(len(h)):
        if h.year[i] < prm["test_start"] or i < prm["min_train"]:
            continue
        tr = np.arange(len(h)) < i
        x = _fx(h, tr)
        p = float(_ridge(x[tr], y[tr], lams)(x[i:i + 1])[0])
        lo, hi = np.percentile(y[tr], [100 / 3, 200 / 3])
        def cat(v, lo=lo, hi=hi):
            return -1 if v < lo else (1 if v > hi else 0)
        pm.append(p)
        cm.append(y[tr].mean())
        ob.append(y[i])
        hits.append(cat(p) == cat(y[i]))
    pm, cm, ob = map(np.asarray, (pm, cm, ob))
    full = pd.concat([h, df[df.year == ty]]).reset_index(drop=True)
    tr = np.arange(len(full)) < len(h)
    x = _fx(full, tr)
    fc = float(_ridge(x[tr], y, lams)(x[-1:])[0])
    q = (100 - prm["pi_level"]) / 2
    lo_r, hi_r = np.percentile(ob - pm, [q, 100 - q])
    b0, b1 = prm["baseline"]
    jj = df.dropna(subset=["jjas_total_mm"])
    nrm = jj[(jj.year >= b0) & (jj.year <= b1)].jjas_total_mm.mean()
    msss = 100 * (1 - np.mean((ob - pm) ** 2) / np.mean((ob - cm) ** 2))
    return {"forecast_pct": 100 * fc / nrm, "lo_pct": 100 * (fc + lo_r) / nrm,
            "hi_pct": 100 * (fc + hi_r) / nrm, "msss": msss, "skill_abs": abs(msss),
            "r": float(np.corrcoef(pm, ob)[0, 1]), "hit_rate": 100 * float(np.mean(hits)),
            "n_test": len(pm), "forecast_mm": fc, "normal_mm": nrm}


# ----------------------------------------------------------------- statistics
def mann_kendall_sen(y, t, alpha=0.05):
    y, t = np.asarray(y, float), np.asarray(t, float)
    ok = np.isfinite(y) & np.isfinite(t)
    y, t = y[ok], t[ok]
    n = y.size
    iu = np.triu_indices(n, 1)
    s = float(np.sign((y[None, :] - y[:, None])[iu]).sum())
    _, c = np.unique(y, return_counts=True)
    c = c[c > 1].astype(float)
    var = (n * (n - 1) * (2 * n + 5) - (c * (c - 1) * (2 * c + 5)).sum()) / 18.0
    z = 0.0 if s == 0 else (s - np.sign(s)) / math.sqrt(var)
    p = float(2 * norm.sf(abs(z)))
    dt = (t[None, :] - t[:, None])[iu]
    slopes = np.sort(((y[None, :] - y[:, None])[iu] / dt)[dt != 0])
    slope = float(np.median(slopes))
    cc = norm.ppf(1 - alpha / 2) * math.sqrt(var)
    ranks = np.arange(1, slopes.size + 1)
    lo = float(np.interp((slopes.size - cc) / 2, ranks, slopes))
    hi = float(np.interp((slopes.size + cc) / 2 + 1, ranks, slopes))
    return {"slope": slope, "p": p, "lo": lo, "hi": hi, "sig": p < alpha}


def spi(monthly, scale, start_year, cal):
    x = np.asarray(monthly, float)
    acc = np.full_like(x, np.nan)
    for i in range(scale - 1, x.size):
        w = x[i - scale + 1:i + 1]
        acc[i] = w.sum() if np.isfinite(w).all() else np.nan
    years = start_year + np.arange(x.size) // 12
    months = np.arange(x.size) % 12
    out = np.full_like(acc, np.nan)
    calm = (years >= cal[0]) & (years <= cal[1])
    for m in range(12):
        sel = months == m
        cv = acc[sel & calm]
        cv = cv[np.isfinite(cv)]
        q = (cv == 0).mean()
        pos = cv[cv > 0]
        mean = pos.mean()
        a = math.log(mean) - np.log(pos).mean()
        alpha = (1 + math.sqrt(1 + 4 * a / 3)) / (4 * a)
        beta = mean / alpha
        v = acc[sel]
        h = q + (1 - q) * np.where(v > 0, gamma_dist.cdf(v, a=alpha, scale=beta), 0.0)
        out[sel] = np.clip(np.where(np.isfinite(v), norm.ppf(h), np.nan), -3.09, 3.09)
    return out


def gev_fit(x):
    from scipy.special import gamma as G

    s = np.sort(np.asarray(x, float))
    n = s.size
    i = np.arange(1, n + 1)
    b0 = s.mean()
    b1 = np.sum((i - 1) / (n - 1) * s) / n
    b2 = np.sum((i - 1) * (i - 2) / ((n - 1) * (n - 2)) * s) / n
    l1, l2, l3 = b0, 2 * b1 - b0, 6 * b2 - 6 * b1 + b0
    cc = 2 / (3 + l3 / l2) - math.log(2) / math.log(3)
    k = 7.8590 * cc + 2.9554 * cc**2
    sig = l2 * k / ((1 - 2 ** (-k)) * G(1 + k))
    mu = l1 - sig * (1 - G(1 + k)) / k
    c, loc, scale = genextreme.fit(s, k, loc=mu, scale=sig)
    return c, loc, scale


def permutation(values, is_phase, is_neutral, n_perm, seed):
    v = np.asarray(values, float)
    pool = is_phase | is_neutral
    vp, lab = v[pool], is_phase[pool]
    n1, n0 = lab.sum(), (~lab).sum()

    def d(lb):
        return float(np.where(lb, 1.0 / n1, -1.0 / n0) @ vp)

    obs = d(lab)
    rng = np.random.default_rng(seed)
    ex = sum(abs(d(rng.permutation(lab))) >= abs(obs) - 1e-12 for _ in range(n_perm))
    return obs, (ex + 1) / (n_perm + 1), vp[lab].mean(), vp[~lab].mean()


# ----------------------------------------------------------------- recomputation
def recompute(claim, df):
    m = claim["method"]
    name, prm, v = m["name"], m["params"], claim["values"]
    col = prm.get("column", "jjas_total_mm")
    if name == "pct_of_normal":
        b0, b1 = prm["baseline"]
        base = df[(df.year >= b0) & (df.year <= b1)][col]
        normal = base.mean()
        total = float(df[df.year == prm["year"]][col].iloc[0])
        return {"total": total, "normal": normal, "pct_of_normal": 100 * total / normal,
                "departure": 100 * total / normal - 100}
    if name == "rank_in_record":
        x = df[col].to_numpy()
        val = float(df[df.year == prm["year"]][col].iloc[0])
        rank = (x < val).sum() + 1 if v["which"] == "driest" else (x > val).sum() + 1
        return {"rank": rank, "n_years": x.size, "percentile": 100 * (x <= val).sum() / x.size}
    if name == "agreement_v1":
        z = df.z.to_numpy()
        cats = np.where(z < -prm["tercile_z"], -1, np.where(z > prm["tercile_z"], 1, 0))
        counts = {c: int((cats == c).sum()) for c in (-1, 0, 1)}
        modal = max(counts, key=lambda c: (counts[c], c == 0))
        t = df.total_mm.to_numpy()
        cv = t.std() / t.mean()
        return {"score": round(100 * counts[modal] / z.size * (1 - min(cv, 1))),
                "n_agree": counts[modal], "n_sources": z.size}
    if name == "mann_kendall_sen":
        r = mann_kendall_sen(df.jjas_total_mm, df.year)
        k = prm["slope_scale"]
        return {"slope": r["slope"] * k, "ci_lo": r["lo"] * k, "ci_hi": r["hi"] * k,
                "p_value": r["p"]}
    if name == "trend_sign_agreement":
        out, signs, sig = {}, [], 0
        for src, g in df.groupby("source"):
            r = mann_kendall_sen(g.jjas_total_mm, g.year)
            out[f"slope_{src}"] = r["slope"] * prm["slope_scale"]
            signs.append(np.sign(r["slope"]))
            sig += r["sig"]
        pos, neg = sum(s > 0 for s in signs), sum(s < 0 for s in signs)
        out.update(n_same=max(pos, neg) if pos != neg else pos, n_sig=sig)
        return out
    if name == "etccdi_trends":
        out = {}
        for col, key in (("WETDAYS", "wet"), ("R20mm", "heavy"), ("Rx1day", "rx1")):
            r = mann_kendall_sen(df[col], df.year)
            out[f"{key}_slope"], out[f"{key}_p"] = r["slope"] * 10, r["p"]
        return out
    if name == "onset_trend":
        out = {}
        for col, key in (("onset_doy", "onset"), ("withdrawal_doy", "withdrawal")):
            r = mann_kendall_sen(df[col], df.year)
            out[f"{key}_slope"], out[f"{key}_p"] = r["slope"] * 10, r["p"]
        return out
    if name == "permutation_composite":
        ph = (df.phase == prm["phase"]).to_numpy()
        ne = (df.phase == "Neutral").to_numpy()
        b0, b1 = prm["baseline"]
        normal = df[(df.year >= b0) & (df.year <= b1)].jjas_total_mm.mean()
        dep = (100 * (df.jjas_total_mm - normal) / normal).to_numpy()
        diff, p, pm, nm = permutation(dep, ph, ne, prm["n_perm"], prm["seed"])
        return {"diff": diff, "p_value": p, "phase_mean": pm, "neutral_mean": nm,
                "n_phase": int(ph.sum()), "n_neutral": int(ne.sum())}
    if name == "spi":
        s = spi(df.total_mm.to_numpy(), prm["scale"], prm["start_year"], prm["calibration"])
        return {"spi": float(s[prm["index"]])}
    if name == "gev_return_period":
        c, loc, scale = gev_fit(df.annual_max_mm.to_numpy())
        rp = 1.0 / genextreme.sf(prm["event_mm"], c, loc, scale)
        return {"return_period": rp, "rl100": genextreme.isf(0.01, c, loc, scale)}
    if name == "gev_return_levels":
        x = df.annual_max_mm.to_numpy()
        c, loc, scale = gev_fit(x)
        out = {f"rl{int(t)}": genextreme.isf(1.0 / t, c, loc, scale) for t in prm["periods"]}
        rng = np.random.default_rng(prm["seed"])
        boots = []
        for _ in range(prm["n_boot"]):
            try:
                cb, lb, sb = gev_fit(rng.choice(x, size=x.size, replace=True))
                boots.append(genextreme.isf(0.01, cb, lb, sb))
            except (ValueError, RuntimeError, FloatingPointError):
                pass
        b = np.asarray(boots, dtype=float)
        b = b[np.isfinite(b)]
        out.update(rl100_lo=np.percentile(b, 2.5), rl100_hi=np.percentile(b, 97.5),
                   record_max=x.max(), n_years=x.size)
        return out
    if name == "station_bias":
        b = df.bias_pct.to_numpy()
        return {"median_bias": np.median(b), "median_r": np.median(df.r),
                "q25": np.percentile(b, 25), "q75": np.percentile(b, 75)}
    if name == "ridge_forecast":
        return ridge_forecast(df, prm)
    raise SystemExit(f"unknown method {name}")


def decimals(fmt):
    m = re.search(r"\.(\d+)f", fmt or "")
    return int(m.group(1)) if m else 0


def compare(claim, got):
    ok = True
    tol_rel = {"return_period": 0.02, "rl100": 0.005, "rl100_lo": 0.03, "rl100_hi": 0.03}
    for k, val in got.items():
        if k not in claim["values"] or claim["values"][k] is None:
            continue
        want = claim["values"][k]
        d = decimals(claim["formats"].get(k))
        if k in tol_rel:
            good = abs(val - want) <= tol_rel[k] * abs(want) + 0.5 * 10 ** (-d)
        else:
            good = abs(round(float(val), d) - float(want)) <= 0.5 * 10 ** (-d) + 1e-9
        print(f"  {k:18s} claim={want!s:>12}  recomputed={val:.6g}  {'OK' if good else 'MISMATCH'}")
        ok &= good
    return ok


# ----------------------------------------------------------------- from raw (IMD)
IMD_NLAT, IMD_NLON = 129, 135


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _get(ptr, raw_dir, cache):
    local = (raw_dir / ptr["local_path"]) if raw_dir else (cache / Path(ptr["local_path"]).name)
    if not local.exists():
        cache.mkdir(exist_ok=True)
        req = ptr["request"]
        data = urllib.parse.urlencode(req.get("form", {})).encode() if req.get("form") else None
        print("  downloading", ptr["url"], req.get("form", ""))
        with urllib.request.urlopen(urllib.request.Request(ptr["url"], data=data), timeout=300) as r:
            local.write_bytes(r.read())
    if _sha(local) != ptr["sha256"]:
        raise SystemExit(f"checksum mismatch for {local}")
    return local


def imd_region_jjas_from_raw(raw_ptrs, mask, raw_dir):
    """Recompute JJAS region-mean totals from IMD binary files and mask.csv."""
    lat0, lon0, d = 6.5, 66.5, 0.25
    ii = np.rint((mask.lat - lat0) / d).astype(int).to_numpy()
    jj = np.rint((mask.lon - lon0) / d).astype(int).to_numpy()
    w = mask.area_weight.to_numpy()
    if "in_footprint_imd" in mask:
        w = w * mask.in_footprint_imd.to_numpy()
    w = w / w.sum()
    totals = {}
    cache = HERE / "raw_cache"
    rt = {}
    for p in raw_ptrs:
        if p["source"] != "imd":
            continue
        if "archive" in p["local_path"]:
            year = int(re.search(r"ind(\d{4})", p["local_path"]).group(1))
            nd = 366 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 365
            a = np.fromfile(_get(p, raw_dir, cache), dtype="<f4").reshape(nd, IMD_NLAT, IMD_NLON)
            doy0 = (pd.Timestamp(year, 6, 1) - pd.Timestamp(year, 1, 1)).days
            jjas = a[doy0:doy0 + 122][:, ii, jj].astype(float)
            jjas[jjas == -999] = np.nan
            if np.isnan(jjas).any():
                continue
            totals[year] = float((jjas.sum(axis=0) * w).sum())
        elif "realtime" in p["local_path"]:
            day = pd.Timestamp(Path(p["local_path"]).stem)
            if 6 <= day.month <= 9:
                rt[day] = p
    if rt:
        year = next(iter(rt)).year
        days = pd.date_range(f"{year}-06-01", f"{year}-09-30")
        if all(dd in rt for dd in days):
            acc = 0.0
            for dd in days:
                a = np.fromfile(_get(rt[dd], raw_dir, cache), dtype="<f4").reshape(IMD_NLAT, IMD_NLON)
                acc += float((a[ii, jj].astype(float) * w).sum())
            totals[year] = acc
    return totals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-raw", action="store_true")
    ap.add_argument("--raw-dir", type=Path, default=None,
                    help="directory containing raw/... files (default: download)")
    a = ap.parse_args()
    claim = json.loads((HERE / "claim.json").read_text())
    df = pd.read_csv(HERE / "slice.csv")
    print(f"Claim {claim['id']} ({claim['kind']}, {claim['region_id']})")
    if a.from_raw:
        if "jjas_total_mm" not in df or "source" in df or claim["sources"][0]["source_id"] != "imd":
            raise SystemExit("--from-raw is implemented for IMD seasonal-total claims; for this "
                             "claim use raw_pointer.json + docs/METHODS.md to re-derive slice.csv")
        mask = pd.read_csv(HERE / "mask.csv")
        ptrs = json.loads((HERE / "raw_pointer.json").read_text())
        tot = imd_region_jjas_from_raw(ptrs, mask, a.raw_dir)
        worst = 0.0
        for y, val in zip(df.year, df.jjas_total_mm):
            if y in tot:
                worst = max(worst, abs(tot[y] - val))
        print(f"  raw -> slice check: {len(tot)} seasons rebuilt, max |diff| = {worst:.4f} mm")
        if worst > 0.05:
            raise SystemExit("slice does not match raw data")
        df["jjas_total_mm"] = [tot.get(y, v) for y, v in zip(df.year, df.jjas_total_mm)]
    got = recompute(claim, df)
    ok = compare(claim, got)
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
