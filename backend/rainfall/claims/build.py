"""Build Claim objects (and their data slices) from the derived products.

Every claim stores the exact input slice it was computed from
(data/derived/slices/<id>.csv) and gets a reproduce bundle
(data/reproduce/<id>.zip) with a standalone script that recomputes it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config, provenance, store
from rainfall.analysis import climatology, composites, consensus, gev, spi, trend
from rainfall.analysis import forecast as fcast
from rainfall.claims.model import (
    AgreementInfo,
    Claim,
    Extent,
    Method,
    Reproduce,
    SourceRef,
    claim_id,
    query_hash,
    template_has_literal_numbers,
)
from rainfall.harmonise.build import code_version
from rainfall.ingest import files
from rainfall.sources import REGISTRY

log = logging.getLogger(__name__)

SEASON = "JJAS"
SEASON_MONTHS = (6, 7, 8, 9)
CURRENT_YEAR = 2026
BASE = climatology.BASELINE
LONG_START = 1901
EXT_START = 1951
COMMON = (1981, 2025)
REFS = {
    "mk": "Mann (1945); Kendall (1975); Sen (1968); Gilbert (1987)",
    "fdr": "Benjamini & Hochberg (1995); Wilks (2016)",
    "spi": "McKee, Doesken & Kleist (1993)",
    "gev": "Coles (2001); Hosking (1990)",
    "etccdi": "Zhang et al. (2011), ETCCDI",
    "onset": "Liebmann et al. (2012)",
    "enso": "NOAA CPC ONI episode definition",
    "perm": "Permutation test (e.g. Good 2005)",
    "ridge": "Hoerl & Kennard (1970); Murphy (1988) MSE skill score",
}


@dataclass
class Built:
    claim: Claim
    slice: pd.DataFrame
    raw: list[dict[str, Any]] = field(default_factory=list)
    mask: pd.DataFrame | None = None


def _src_ref(source_id: str, provisional: bool = False) -> SourceRef:
    s = REGISTRY[source_id]
    man = provenance.load({"merra2": "merra2_power", "chirps_v3": "chirps_v3"}.get(source_id,
                                                                                 source_id))
    accessed = max((e.accessed for e in man.values()), default=s.verified_on)[:10]
    return SourceRef(source_id=source_id, dataset=s.name, version=s.version,
                     doi_or_url=s.doi_or_url, accessed=accessed, provisional=provisional)


def _region_extent(region_id: str, t0: str, t1: str, season: str | None = SEASON) -> Extent:
    r = store.region(region_id)
    return Extent(region_id=region_id, region_name=r["name"], bbox=r["bbox"], time=[t0, t1],
                  season=season)


def _seasonal(source: str, region_id: str) -> tuple[pd.Series, set[int]]:
    """JJAS totals by year (complete seasons only) + set of provisional years."""
    s = store.region_series(source, region_id)
    prov = store.region_provisional()
    s = s[s.index.month.isin(SEASON_MONTHS)]
    cnt = s.groupby(s.index.year).count()
    tot = s.groupby(s.index.year).sum()[cnt == len(SEASON_MONTHS)]
    pv = {int(y) for y in prov[prov].index.year} if source == "imd" else set()
    return tot.astype(float), pv


def _mask_frame(region_id: str, sources: list[str]) -> pd.DataFrame:
    m = store.mask(region_id)
    w = store.weights()
    rows = np.argwhere(m.values)
    df = pd.DataFrame({"lat": m.lat.values[rows[:, 0]], "lon": m.lon.values[rows[:, 1]],
                       "area_weight": w.values[rows[:, 0], rows[:, 1]]})
    for s in sources:
        ds = store.monthly(s, include_provisional=False)
        x = ds["pr_total"].values
        valid = np.isfinite(x).mean(axis=0) >= 0.99
        df[f"in_footprint_{s}"] = valid[rows[:, 0], rows[:, 1]]
    return df


def _raw_pointers(sources: list[str], years: list[int] | None = None) -> list[dict[str, Any]]:
    out = []
    for s in sources:
        msrc = {"merra2": "merra2_power"}.get(s, s)
        for e in provenance.load(msrc).values():
            if s == "imd" and years is not None:
                y = e.local_path.split("ind")[-1][:4] if "archive" in e.local_path else None
                if "archive" in e.local_path and (y is None or int(y) not in years):
                    continue
                if "realtime" in e.local_path and CURRENT_YEAR not in years:
                    continue
            if s == "chirps_v3" and years is not None:
                cy = int(e.local_path.split("chirps-v3.0.")[1][:4])
                if cy not in years:
                    continue
            out.append({"source": s, "url": e.url, "request": e.request,
                        "local_path": e.local_path, "sha256": e.sha256, "bytes": e.bytes,
                        "accessed": e.accessed})
    return out


def _finish(kind: str, region_id: str, params: dict[str, Any], source_ids: list[str],
            **kw: Any) -> Claim:
    cv = code_version()
    qh = query_hash(kind, region_id, params, source_ids, cv)
    cid = claim_id(qh)
    tmpl = kw["statement_template"]
    if template_has_literal_numbers(tmpl):
        raise ValueError(f"template for {kind} contains literal numbers: {tmpl}")
    return Claim(id=cid, kind=kind, region_id=region_id,
                 reproduce=Reproduce(query_hash=qh, script_path=f"/api/claims/{cid}/reproduce"),
                 computed_at=provenance.utc_now(), code_version=cv, **kw)


def p_text(p: float) -> str:
    """Display form of a p-value: '< 0.001' or '= 0.123'."""
    return "< 0.001" if p < 0.001 else f"= {p:.3f}"


def _rnd(x: float, n: int = 1) -> float:
    return float(round(float(x), n))


# ----------------------------------------------------------------------------- claims
def season_status(region_id: str) -> Built | None:
    s, pv = _seasonal("imd", region_id)
    if CURRENT_YEAR not in s.index:
        return None
    base = s.loc[BASE[0]:BASE[1]]
    normal = base.mean()
    total = s.loc[CURRENT_YEAR]
    pct = 100 * total / normal
    dep = pct - 100
    slice_ = pd.DataFrame({"year": base.index.tolist() + [CURRENT_YEAR],
                           "jjas_total_mm": base.tolist() + [total],
                           "provisional": [False] * len(base) + [CURRENT_YEAR in pv]})
    values = {"region": store.region(region_id)["name"], "season_year": CURRENT_YEAR,
              "total": _rnd(total), "normal": _rnd(normal), "pct_of_normal": _rnd(pct),
              "departure": _rnd(dep), "baseline_start": BASE[0], "baseline_end": BASE[1]}
    c = _finish(
        "season_status", region_id, {"season": SEASON, "year": CURRENT_YEAR, "baseline": BASE},
        ["imd"],
        statement_template=("{region} received {total} mm of monsoon (June–September) rain in "
                            "{season_year}, {pct_of_normal}% of its {baseline_start}–"
                            "{baseline_end} average of {normal} mm."),
        values=values,
        formats={"total": "{:,.1f}", "normal": "{:,.1f}", "pct_of_normal": "{:.1f}",
                 "departure": "{:+.1f}", "season_year": "{}", "baseline_start": "{}",
                 "baseline_end": "{}"},
        unit="% of normal", provisional=True,
        method=Method(name="pct_of_normal",
                      params={"season": SEASON, "baseline": list(BASE), "year": CURRENT_YEAR,
                              "value_key": "pct_of_normal"}),
        sources=[_src_ref("imd", provisional=True)],
        extent=_region_extent(region_id, f"{BASE[0]}-06-01", f"{CURRENT_YEAR}-09-30"),
        caveats=["IMD 2026 values are provisional (real-time analysis).",
                 "Normal = mean of 1991–2020 JJAS totals from the IMD gridded archive."],
        notability=min(abs(dep) / 20.0, 1.0),
        chart={"type": "bars", "x": "year", "y": "jjas_total_mm", "highlight": CURRENT_YEAR,
               "reference": _rnd(normal)},
    )
    return Built(c, slice_, _raw_pointers(["imd"], list(range(BASE[0], BASE[1] + 1))
                                          + [CURRENT_YEAR]),
                 _mask_frame(region_id, ["imd"]))


def season_rank(region_id: str) -> Built | None:
    s, pv = _seasonal("imd", region_id)
    if CURRENT_YEAR not in s.index:
        return None
    s = s.loc[LONG_START:]
    r = climatology.rank_in_record(s.values, float(s.loc[CURRENT_YEAR]))
    driest = r["rank_driest"] <= r["rank_wettest"]
    rank = r["rank_driest"] if driest else r["rank_wettest"]
    values = {"region": store.region(region_id)["name"], "season_year": CURRENT_YEAR,
              "rank": int(rank), "n_years": r["n_years"], "first_year": int(s.index.min()),
              "which": "driest" if driest else "wettest", "percentile": _rnd(r["percentile"])}
    c = _finish(
        "season_rank", region_id, {"season": SEASON, "year": CURRENT_YEAR}, ["imd"],
        statement_template=("Measured against every monsoon since {first_year}, {season_year} "
                            "was the {rank}{rank_suffix} {which} of {n_years} seasons in "
                            "{region} (percentile {percentile})."),
        values={**values, "rank_suffix": _suffix(int(rank))},
        formats={"percentile": "{:.1f}", "season_year": "{}", "first_year": "{}", "rank": "{}",
                 "n_years": "{}"},
        unit="rank", provisional=True,
        method=Method(name="rank_in_record",
                      params={"season": SEASON, "year": CURRENT_YEAR,
                              "percentile_definition": "100 * share of years <= this year"}),
        sources=[_src_ref("imd", provisional=True)],
        extent=_region_extent(region_id, f"{LONG_START}-06-01", f"{CURRENT_YEAR}-09-30"),
        caveats=["2026 is provisional; the rest of the record is the IMD archive."],
        notability=max(0.0, 1.0 - (rank - 1) / 10.0),
        chart={"type": "rank", "x": "year", "y": "jjas_total_mm", "highlight": CURRENT_YEAR},
    )
    slice_ = pd.DataFrame({"year": s.index, "jjas_total_mm": s.values,
                           "provisional": [y in pv for y in s.index]})
    return Built(c, slice_, _raw_pointers(["imd"], list(range(LONG_START, CURRENT_YEAR + 1))),
                 _mask_frame(region_id, ["imd"]))


def _suffix(n: int) -> str:
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def season_consensus(region_id: str) -> Built | None:
    srcs = store.sources_for_region(region_id)
    z, totals, rows = {}, {}, []
    for s in srcs:
        ser, _ = _seasonal(s, region_id)
        if CURRENT_YEAR not in ser.index:
            continue
        nrm = ser.loc[BASE[0]:BASE[1]]
        if len(nrm) < 25:
            continue
        mu, sd = nrm.mean(), nrm.std(ddof=1)
        t = float(ser.loc[CURRENT_YEAR])
        z[s], totals[s] = (t - mu) / sd, t
        rows.append({"source": s, "total_mm": t, "normal_mm": mu, "std_mm": sd,
                     "z": (t - mu) / sd, "pct_of_normal": 100 * t / mu})
    if len(z) < 2:
        return None
    ag = consensus.agreement(z, totals)
    labels = {s: store.MONTHLY_SOURCES[s]["label"] for s in z}
    n_agree = sum(1 for c in ag.categories.values() if c == ag.modal_category)
    missing = [store.MONTHLY_SOURCES[s]["label"] for s in store.sources_for_region(region_id)
               if s not in z]
    values = {"region": store.region(region_id)["name"], "season_year": CURRENT_YEAR,
              "n_agree": n_agree, "n_sources": len(z), "category": ag.modal_category,
              "score": ag.score, "label": ag.label, "score_max": 100}
    c = _finish(
        "season_consensus", region_id, {"season": SEASON, "year": CURRENT_YEAR,
                                        "baseline": BASE}, list(z),
        statement_template=("{n_agree} of {n_sources} datasets place {region}'s {season_year} "
                            "monsoon in the same '{category}' tercile of their own baseline "
                            "seasons; agreement score {score} of "
                            "{score_max} ({label})."),
        values=values, formats={"score": "{:.0f}", "season_year": "{}", "n_agree": "{}",
                                "n_sources": "{}", "score_max": "{}"},
        unit="agreement score (0–100)", provisional=True,
        method=Method(name="agreement_v1",
                      params={"season": SEASON, "year": CURRENT_YEAR, "baseline": list(BASE),
                              "tercile_z": consensus.TERCILE_Z},
                      references=["PLAN.md §3.2 (agreement_v1)"]),
        sources=[_src_ref(s, provisional=(s == "imd")) for s in z],
        agreement=AgreementInfo(
            score=ag.score, label=ag.label, sources_compared=[labels[s] for s in z],
            sign_agreement=f"{n_agree}/{len(z)}",
            components={"category_agreement": ag.category_agreement,
                        "magnitude_agreement": ag.magnitude_agreement, "cv": ag.cv,
                        "categories": {labels[k]: v for k, v in ag.categories.items()}}),
        extent=_region_extent(region_id, f"{BASE[0]}-06-01", f"{CURRENT_YEAR}-09-30"),
        caveats=[f"Not available for {CURRENT_YEAR}: {', '.join(missing)}."] if missing else [],
        notability=0.3,
        chart={"type": "sources", "x": "source", "y": "pct_of_normal"},
    )
    return Built(c, pd.DataFrame(rows), _raw_pointers(list(z), list(range(BASE[0], BASE[1] + 1))
                                                     + [CURRENT_YEAR]),
                 _mask_frame(region_id, [s for s in z if store.MONTHLY_SOURCES[s]["cell"]]))


def _trend_phrase(r: trend.TrendResult) -> str:
    return {"increasing": "increased", "decreasing": "decreased"}.get(r.direction,
                                                                      "shown no significant trend")


def long_trend(region_id: str, start: int = LONG_START, end: int = 2025) -> Built | None:
    s, _ = _seasonal("imd", region_id)
    s = s.loc[start:end]
    if len(s) < 30:
        return None
    r = trend.mann_kendall_sen(s.values, s.index.values)
    normal = s.loc[BASE[0]:BASE[1]].mean()
    per_dec = r.slope * 10
    values = {"region": store.region(region_id)["name"], "direction": _trend_phrase(r),
              "slope": _rnd(per_dec, 1), "ci_lo": _rnd(r.slope_ci[0] * 10, 1),
              "ci_hi": _rnd(r.slope_ci[1] * 10, 1), "p_value": _rnd(r.p_value, 3),
              "p_value_text": p_text(r.p_value),
              "start_year": start, "end_year": end, "n_years": r.n,
              "pct_per_decade": _rnd(100 * per_dec / normal, 2), "conf": 95}
    tmpl = ("Monsoon (JJAS) rainfall over {region} has {direction} since {start_year}: Sen's "
            "slope {slope} mm per decade ({conf}% CI {ci_lo} to {ci_hi}), Mann-Kendall "
            "p {p_value_text}.")
    effect = min(abs(per_dec) * (end - start) / 10 / normal / 0.15, 1.0)
    c = _finish(
        "trend", region_id, {"season": SEASON, "start": start, "end": end}, ["imd"],
        statement_template=tmpl, values=values,
        formats={"slope": "{:+.1f}", "ci_lo": "{:+.1f}", "ci_hi": "{:+.1f}",
                 "p_value": "{:.3f}", "start_year": "{}", "end_year": "{}", "n_years": "{}",
                 "pct_per_decade": "{:+.2f}", "conf": "{}"},
        unit="mm/decade",
        method=Method(name="mann_kendall_sen", alpha=0.05, p_value=r.p_value,
                      ci=[r.slope_ci[0] * 10, r.slope_ci[1] * 10],
                      params={"season": SEASON, "start": start, "end": end,
                              "slope_scale": 10, "value_key": "slope"},
                      references=[REFS["mk"]]),
        sources=[_src_ref("imd")],
        extent=_region_extent(region_id, f"{start}-06-01", f"{end}-09-30"),
        notability=effect * (1 - r.p_value) * (1.0 if r.significant else 0.4),
        chart={"type": "trend", "x": "year", "y": "jjas_total_mm",
               "fit": {"slope_per_year": r.slope, "intercept": r.intercept}},
    )
    return Built(c, pd.DataFrame({"year": s.index, "jjas_total_mm": s.values}),
                 _raw_pointers(["imd"], list(range(start, end + 1))),
                 _mask_frame(region_id, ["imd"]))


def trend_consensus(region_id: str) -> Built | None:
    rows, slopes = [], {}
    for src in ("imd", "chirps_v3", "merra2"):
        if src not in store.sources_for_region(region_id):
            continue
        s, _ = _seasonal(src, region_id)
        s = s.loc[COMMON[0]:COMMON[1]]
        if len(s) < COMMON[1] - COMMON[0] + 1:
            continue
        r = trend.mann_kendall_sen(s.values, s.index.values)
        slopes[src] = r
        rows += [{"source": src, "year": int(y), "jjas_total_mm": float(v)}
                 for y, v in s.items()]
    if len(slopes) < 2:
        return None
    signs = {k: np.sign(v.slope) for k, v in slopes.items()}
    pos = sum(1 for v in signs.values() if v > 0)
    neg = sum(1 for v in signs.values() if v < 0)
    n_same, sign = (pos, "positive") if pos >= neg else (neg, "negative")
    n_sig = sum(1 for v in slopes.values() if v.significant)
    lab = {k: store.MONTHLY_SOURCES[k]["label"] for k in slopes}
    values = {"region": store.region(region_id)["name"], "n_same": n_same,
              "n_sources": len(slopes), "sign": sign, "n_sig": n_sig,
              "start_year": COMMON[0], "end_year": COMMON[1],
              **{f"slope_{k}": _rnd(v.slope * 10, 1) for k, v in slopes.items()}}
    values.update({f"label_{k}": lab[k] for k in slopes}, alpha_pct=5)
    parts = ", ".join(f"{{label_{k}}} {{slope_{k}}}" for k in slopes)
    tmpl = ("Over {start_year}–{end_year}, {n_same} of {n_sources} datasets show a {sign} JJAS "
            "trend for {region} (mm per decade: " + parts + "); {n_sig} of {n_sources} are "
            "statistically significant at the {alpha_pct}% level.")
    score = 100.0 * n_same / len(slopes) * (0.5 + 0.5 * n_sig / len(slopes))
    c = _finish(
        "trend_consensus", region_id, {"season": SEASON, "period": COMMON}, list(slopes),
        statement_template=tmpl, values=values,
        formats={**{f"slope_{k}": "{:+.1f}" for k in slopes}, "start_year": "{}",
                 "end_year": "{}", "n_same": "{}", "n_sources": "{}", "n_sig": "{}",
                 "alpha_pct": "{}"},
        unit="mm/decade",
        method=Method(name="trend_sign_agreement", alpha=0.05,
                      params={"season": SEASON, "period": list(COMMON), "slope_scale": 10},
                      references=[REFS["mk"]]),
        sources=[_src_ref(s) for s in slopes],
        agreement=AgreementInfo(score=round(score), label=consensus.label(score),
                                sources_compared=[lab[k] for k in slopes],
                                sign_agreement=f"{n_same}/{len(slopes)}",
                                components={"p_values": {lab[k]: v.p_value
                                                         for k, v in slopes.items()},
                                            "rule": "100 x sign share x (0.5 + 0.5 x "
                                                    "significant share)"}),
        extent=_region_extent(region_id, f"{COMMON[0]}-06-01", f"{COMMON[1]}-09-30"),
        notability=0.25 * n_same / len(slopes) * (0.3 + 0.7 * n_sig / len(slopes)),
        chart={"type": "multi_line", "x": "year", "y": "jjas_total_mm", "group": "source"},
    )
    return Built(c, pd.DataFrame(rows), _raw_pointers(list(slopes), list(range(*COMMON))
                                                     + [COMMON[1]]),
                 _mask_frame(region_id, list(slopes)))


def extremes_trend(region_id: str) -> Built | None:
    ds = xr.open_dataset(store.derived_dir() / "region_etccdi.nc").sel(region=region_id)
    ds = ds.sel(year=slice(EXT_START, 2025))
    wet = ds["WETDAYS"].to_series().dropna()
    heavy = ds["R20mm"].to_series().dropna()
    rx = ds["Rx1day"].to_series().dropna()
    if len(wet) < 40:
        return None
    rw = trend.mann_kendall_sen(wet.values, wet.index.values)
    rh = trend.mann_kendall_sen(heavy.values, heavy.index.values)
    rr = trend.mann_kendall_sen(rx.values, rx.index.values)
    values = {"region": store.region(region_id)["name"], "start_year": EXT_START,
              "end_year": 2025, "wet_slope": _rnd(rw.slope * 10, 2), "wet_p": _rnd(rw.p_value, 3),
              "wet_p_text": p_text(rw.p_value), "heavy_p_text": p_text(rh.p_value),
              "rx1_p_text": p_text(rr.p_value),
              "heavy_slope": _rnd(rh.slope * 10, 2), "heavy_p": _rnd(rh.p_value, 3),
              "rx1_slope": _rnd(rr.slope * 10, 2), "rx1_p": _rnd(rr.p_value, 3),
              "heavy_threshold": 20, "wet_threshold": 1}
    tmpl = ("Since {start_year}, the number of rainy days (≥ {wet_threshold} mm) a year over "
            "{region} has changed by {wet_slope} per decade (p {wet_p_text}) and heavy-rain days "
            "(≥ {heavy_threshold} mm) by {heavy_slope} per decade (p {heavy_p_text}); the "
            "wettest day of the year changed by {rx1_slope} mm per decade (p {rx1_p_text}).")
    sig = [r for r in (rw, rh, rr) if r.significant]
    c = _finish(
        "extremes_trend", region_id, {"start": EXT_START, "end": 2025}, ["imd"],
        statement_template=tmpl, values=values,
        formats={"wet_slope": "{:+.2f}", "heavy_slope": "{:+.2f}", "rx1_slope": "{:+.2f}",
                 "wet_p": "{:.3f}", "heavy_p": "{:.3f}", "rx1_p": "{:.3f}",
                 "start_year": "{}", "end_year": "{}", "heavy_threshold": "{}",
                 "wet_threshold": "{}"},
        unit="days/decade; mm/decade",
        method=Method(name="etccdi_trends", alpha=0.05,
                      params={"indices": ["WETDAYS", "R20mm", "Rx1day"], "start": EXT_START,
                              "end": 2025, "slope_scale": 10,
                              "region_mean": "area-weighted mean of cell indices"},
                      references=[REFS["etccdi"], REFS["mk"]]),
        sources=[_src_ref("imd")],
        extent=_region_extent(region_id, f"{EXT_START}-01-01", "2025-12-31", season="ANN"),
        caveats=["Indices computed per 0.25° cell from IMD daily data, then area-averaged."],
        notability=0.2 + 0.25 * len(sig),
        chart={"type": "dual_line", "x": "year", "series": ["WETDAYS", "R20mm"]},
    )
    sl = pd.DataFrame({"year": wet.index, "WETDAYS": wet.values,
                       "R20mm": heavy.reindex(wet.index).values,
                       "Rx1day": rx.reindex(wet.index).values})
    return Built(c, sl, _raw_pointers(["imd"], list(range(EXT_START, 2026))),
                 _mask_frame(region_id, ["imd"]))


def onset_trend(region_id: str) -> Built | None:
    ow = xr.open_dataset(store.derived_dir() / "region_onset.nc").sel(region=region_id)
    o = ow["onset_doy"].to_series().loc[EXT_START:2025].dropna()
    w = ow["withdrawal_doy"].to_series().loc[EXT_START:2025].dropna()
    if len(o) < 40:
        return None
    ro = trend.mann_kendall_sen(o.values, o.index.values)
    rw = trend.mann_kendall_sen(w.values, w.index.values)
    from rainfall.analysis.onset import doy_to_date

    mean_on = o.loc[BASE[0]:BASE[1]].mean()
    mean_wd = w.loc[BASE[0]:BASE[1]].mean()
    values = {"region": store.region(region_id)["name"],
              "onset_date": doy_to_date(2001, round(mean_on)),
              "withdrawal_date": doy_to_date(2001, round(mean_wd)),
              "onset_slope": _rnd(ro.slope * 10, 1), "onset_p": _rnd(ro.p_value, 3),
              "onset_p_text": p_text(ro.p_value), "withdrawal_p_text": p_text(rw.p_value),
              "withdrawal_slope": _rnd(rw.slope * 10, 1), "withdrawal_p": _rnd(rw.p_value, 3),
              "start_year": EXT_START, "end_year": 2025, "baseline_start": BASE[0],
              "baseline_end": BASE[1]}
    tmpl = ("In the gridded IMD record the rainy season over {region} typically starts around "
            "{onset_date} and ends around {withdrawal_date} ({baseline_start}–{baseline_end} "
            "average). Since {start_year} onset has shifted by {onset_slope} days per decade "
            "(p {onset_p_text}) and withdrawal by {withdrawal_slope} days per decade "
            "(p {withdrawal_p_text}).")
    c = _finish(
        "onset_trend", region_id, {"start": EXT_START, "end": 2025}, ["imd"],
        statement_template=tmpl, values=values,
        formats={"onset_slope": "{:+.1f}", "withdrawal_slope": "{:+.1f}",
                 "onset_p": "{:.3f}", "withdrawal_p": "{:.3f}", "start_year": "{}",
                 "end_year": "{}", "baseline_start": "{}", "baseline_end": "{}"},
        unit="days/decade",
        method=Method(name="onset_trend", alpha=0.05,
                      params={"onset_method": "anomalous accumulation on region-mean daily "
                              "rainfall", "start": EXT_START, "end": 2025, "slope_scale": 10},
                      references=[REFS["onset"], REFS["mk"]]),
        sources=[_src_ref("imd")],
        extent=_region_extent(region_id, f"{EXT_START}-01-01", "2025-12-31", season="ANN"),
        caveats=["Gridded-data onset (Liebmann method); not IMD's official onset over Kerala."],
        notability=0.15 + 0.5 * float(ro.significant or rw.significant),
        chart={"type": "range", "x": "year", "series": ["onset_doy", "withdrawal_doy"]},
    )
    sl = pd.DataFrame({"year": o.index, "onset_doy": o.values,
                       "withdrawal_doy": w.reindex(o.index).values})
    return Built(c, sl, _raw_pointers(["imd"], list(range(EXT_START, 2026))),
                 _mask_frame(region_id, ["imd"]))


def _phases(index: str) -> tuple[dict[int, str], list[str]]:
    if index == "enso":
        df = composites.parse_oni(config.DATA_DIR / files.ONI.rel)
        return composites.enso_phase_by_year(df), ["El Niño", "La Niña"]
    s = composites.parse_dmi(config.DATA_DIR / files.DMI.rel)
    return composites.iod_phase_by_year(s), ["Positive IOD", "Negative IOD"]


def teleconnection(region_id: str, index: str, phase_i: int = 0) -> Built | None:
    phases, names = _phases(index)
    phase = names[phase_i]
    s, _ = _seasonal("imd", region_id)
    s = s.loc[EXT_START:2025]
    nrm = s.loc[BASE[0]:BASE[1]].mean()
    dep = 100 * (s - nrm) / nrm
    lab = np.array([phases.get(int(y), "") for y in dep.index])
    ph, ne = lab == phase, lab == "Neutral"
    if ph.sum() < 5:
        return None
    r = composites.permutation_composite(dep.values, ph, ne, n_perm=10000)
    diff, p = float(r["difference"]), float(r["p_value"])
    values = {"region": store.region(region_id)["name"], "phase": phase,
              "n_phase": int(ph.sum()), "n_neutral": int(ne.sum()), "diff": _rnd(diff, 1),
              "p_value": _rnd(p, 3), "p_value_text": p_text(p), "start_year": EXT_START,
              "end_year": 2025,
              "phase_mean": _rnd(float(r["phase_mean"]), 1),
              "neutral_mean": _rnd(float(r["neutral_mean"]), 1)}
    tmpl = ("In {phase} years ({n_phase} seasons, {start_year}–{end_year}) monsoon rainfall "
            "over {region} averaged {phase_mean}% from normal versus {neutral_mean}% in "
            "{n_neutral} neutral years: a difference of {diff} percentage points "
            "(permutation test p {p_value_text}).")
    idx_src = "oni" if index == "enso" else "dmi"
    c = _finish(
        f"{index}_composite", region_id, {"index": index, "phase": phase,
                                          "period": [EXT_START, 2025]}, ["imd", idx_src],
        statement_template=tmpl, values=values,
        formats={"diff": "{:+.1f}", "p_value": "{:.3f}", "n_phase": "{}", "n_neutral": "{}",
                 "start_year": "{}", "end_year": "{}", "phase_mean": "{:+.1f}",
                 "neutral_mean": "{:+.1f}"},
        unit="percentage points",
        method=Method(name="permutation_composite", p_value=p, alpha=0.05,
                      params={"index": index, "phase": phase, "n_perm": 10000,
                              "seed": 20261203, "baseline": list(BASE),
                              "classification": ("ONI JAS season in a CPC El Niño/La Niña "
                                                 "episode" if index == "enso" else
                                                 "JJAS-mean DMI >= +0.4 / <= -0.4 °C")},
                      references=[REFS["enso"] if index == "enso" else "Saji et al. (1999)",
                                  REFS["perm"]]),
        sources=[_src_ref("imd"), _src_ref(idx_src)],
        extent=_region_extent(region_id, f"{EXT_START}-06-01", "2025-09-30"),
        caveats=([] if index == "enso" else
                 ["DMI series ends May 2026, so 2026 is not classified."]),
        notability=min(abs(diff) / 10.0, 1.0) * (1 - p),
        chart={"type": "composite", "x": "year", "y": "departure_pct", "group": "phase"},
    )
    sl = pd.DataFrame({"year": dep.index, "departure_pct": dep.values, "phase": lab,
                       "jjas_total_mm": s.values})
    return Built(c, sl, _raw_pointers(["imd"], list(range(EXT_START, 2026)))
                 + _raw_pointers([idx_src]), _mask_frame(region_id, ["imd"]))


SPI_CLASSES = [(2.0, "extremely wet"), (1.5, "very wet"), (1.0, "moderately wet"),
               (-0.99, "near normal"), (-1.49, "moderately dry"), (-1.99, "severely dry"),
               (-np.inf, "extremely dry")]


def spi_class(v: float) -> str:
    for thr, name in SPI_CLASSES:
        if v >= thr:
            return name
    return "extremely dry"


def spi_status(region_id: str) -> Built | None:
    s = store.region_series("imd", region_id)
    s = s.loc["1901-01-01":f"{CURRENT_YEAR}-09-01"]
    if s.index[-1] != pd.Timestamp(f"{CURRENT_YEAR}-09-01"):
        return None
    full = s.reindex(pd.date_range("1901-01-01", f"{CURRENT_YEAR}-12-01", freq="MS"))
    v = spi.spi(full.values, 4, start_year=1901, calibration=BASE)
    val = float(v[(CURRENT_YEAR - 1901) * 12 + 8])
    values = {"region": store.region(region_id)["name"], "spi": _rnd(val, 2),
              "spi_class": spi_class(val), "season_year": CURRENT_YEAR,
              "baseline_start": BASE[0], "baseline_end": BASE[1], "scale": 4}
    c = _finish(
        "spi", region_id, {"scale": 4, "month": f"{CURRENT_YEAR}-09", "calibration": BASE},
        ["imd"],
        statement_template=("The {scale}-month Standardized Precipitation Index for "
                            "June–September {season_year} over {region} is {spi}, "
                            "'{spi_class}' on the McKee scale (calibrated on {baseline_start}–"
                            "{baseline_end})."),
        values=values, formats={"spi": "{:+.2f}", "season_year": "{}", "baseline_start": "{}",
                                "baseline_end": "{}", "scale": "{}"},
        unit="SPI (standard deviations)", provisional=True,
        method=Method(name="spi", params={"scale": 4, "start_year": 1901,
                                          "calibration": list(BASE),
                                          "index": (CURRENT_YEAR - 1901) * 12 + 8,
                                          "distribution": "gamma (Thom 1958)"},
                      references=[REFS["spi"]]),
        sources=[_src_ref("imd", provisional=True)],
        extent=_region_extent(region_id, "1901-01-01", f"{CURRENT_YEAR}-09-30"),
        notability=min(abs(val) / 2.0, 1.0),
        chart={"type": "spi"},
    )
    sl = pd.DataFrame({"month": full.index.strftime("%Y-%m"), "total_mm": full.values})
    return Built(c, sl, _raw_pointers(["imd"], list(range(1901, CURRENT_YEAR + 1))),
                 _mask_frame(region_id, ["imd"]))


RP_CAP = 10000


def extreme_event(region_id: str) -> Built | None:
    """Largest 2026 (provisional) daily total in the region and its return period."""
    d26 = store.open_zarr("imd_2026_daily.zarr")["pr"]
    m = store.mask(region_id).values
    mx = d26.max("time").values
    mx = np.where(m, mx, np.nan)
    if not np.isfinite(mx).any():
        return None
    i, j = np.unravel_index(np.nanargmax(mx), mx.shape)
    lat, lon = float(d26.lat[i]), float(d26.lon[j])
    ev = float(mx[i, j])
    day = pd.Timestamp(d26.time.values[int(np.nanargmax(d26[:, i, j].values))])
    cells = store.land_mask().values.ravel()
    cidx = int(i * d26.sizes["lon"] + j)
    ix = xr.open_zarr(store.derived_dir() / "imd_etccdi_cells.zarr", consolidated=False)
    pos = int(np.nonzero(np.nonzero(cells)[0] == cidx)[0][0])
    am = ix["Rx1day"].isel(cell=pos).to_series().dropna()
    fit = gev.fit_gev(am.values)
    rp = fit.return_period(ev)
    if not np.isfinite(rp) or rp > RP_CAP:
        return None  # beyond what the record can support; no claim rather than a wild number
    # bootstrap CI for the return period of this event
    rng = np.random.default_rng(20261203)
    rps = []
    for _ in range(500):
        try:
            f = gev.fit_gev(rng.choice(am.values, am.size, replace=True))
            rps.append(f.return_period(ev))
        except (ValueError, RuntimeError, FloatingPointError):
            pass
    rps_a = np.nan_to_num(np.asarray(rps, dtype=float), nan=np.inf, posinf=1e12)
    lo, hi = (float(v) for v in np.percentile(rps_a, [2.5, 97.5]))
    rank_ = int((am.values >= ev).sum() + 1)
    values = {"region": store.region(region_id)["name"], "value": _rnd(ev, 1),
              "date": day.strftime("%d %B %Y"), "lat": lat, "lon": lon,
              "return_period": _rnd(rp, 0) if np.isfinite(rp) else None,
              "rp_lo": _rnd(lo, 0), "rp_hi": _rnd(hi, 0) if hi <= RP_CAP else RP_CAP,
              "start_year": int(am.index.min()), "end_year": int(am.index.max()),
              "rank": rank_, "n_years": int(am.size), "rl100": _rnd(fit.return_level(100), 1)}
    if values["return_period"] is None or values["return_period"] > 1e5:
        return None
    tmpl = ("The heaviest single-day total in {region} in 2026 was {value} mm on {date} "
            "(cell {lat}°N, {lon}°E, provisional). A GEV fit to that cell's annual maxima "
            "({start_year}–{end_year}) puts its return period at about {return_period} years "
            "(95% bootstrap CI {rp_lo} to {rp_hi}).")
    tmpl = tmpl.replace("in 2026", "in {season_year}").replace("95%", "{conf}%")
    if hi > RP_CAP:
        tmpl = tmpl.replace("{rp_lo} to {rp_hi})", "{rp_lo} to more than {rp_hi})")
    values.update(season_year=CURRENT_YEAR, conf=95)
    c = _finish(
        "extreme_event", region_id, {"year": CURRENT_YEAR, "cell": [lat, lon]}, ["imd"],
        statement_template=tmpl, values=values,
        formats={"value": "{:.1f}", "return_period": "{:,.0f}", "rp_lo": "{:,.0f}",
                 "rp_hi": "{:,.0f}", "lat": "{:.2f}", "lon": "{:.2f}", "start_year": "{}",
                 "end_year": "{}", "season_year": "{}", "conf": "{}", "rank": "{}",
                 "n_years": "{}", "rl100": "{:.1f}"},
        unit="years",
        method=Method(name="gev_return_period", params={"n_boot": 500, "seed": 20261203,
                                                        "event_mm": ev, "fit": fit.as_dict()},
                      ci=[float(lo), float(min(hi, RP_CAP))], references=[REFS["gev"]]),
        sources=[_src_ref("imd", provisional=True)],
        extent=Extent(region_id=region_id, region_name=store.region(region_id)["name"],
                      bbox=[lon - .125, lat - .125, lon + .125, lat + .125],
                      time=[f"{am.index.min()}-01-01", day.strftime("%Y-%m-%d")],
                      season="ANN", point=[lon, lat]),
        provisional=True,
        caveats=["The 2026 daily value is provisional; the fit uses the IMD archive only.",
                 "Return periods beyond ~2x the record length are highly uncertain."],
        notability=min(np.log10(max(rp, 1)) / 2.0, 1.0),
        chart={"type": "return", "x": "year", "y": "annual_max_mm", "event": _rnd(ev, 1)},
    )
    sl = pd.DataFrame({"year": am.index, "annual_max_mm": am.values})
    return Built(c, sl, _raw_pointers(["imd"], list(range(int(am.index.min()), 2026))
                                      + [CURRENT_YEAR]), None)


def station_check() -> Built | None:
    d = json.loads((store.derived_dir() / "stations.json").read_text())["stations"]
    if len(d) < 5:
        return None
    bias = np.array([s["imd"]["bias_pct"] for s in d])
    r = np.array([s["imd"]["r"] for s in d])
    yrs = [y for s in d for y in s["years"]]
    values = {"n_stations": len(d), "median_bias": _rnd(np.median(bias), 1),
              "median_r": _rnd(np.median(r), 2), "first_year": int(min(yrs)),
              "last_year": int(max(yrs)), "q25": _rnd(np.percentile(bias, 25), 1),
              "q75": _rnd(np.percentile(bias, 75), 1)}
    tmpl = ("At {n_stations} GHCN-Daily gauges, the IMD grid cell's JJAS total differs from the "
            "gauge by a median {median_bias}% (middle half of gauges: {q25}% to {q75}%), with a "
            "median correlation of {median_r} across complete seasons ({first_year}–"
            "{last_year}).")
    c = _finish(
        "station_check", "india", {"rule": "complete JJAS seasons"}, ["imd", "ghcn"],
        statement_template=tmpl, values=values,
        formats={"median_bias": "{:+.1f}", "median_r": "{:.2f}", "q25": "{:+.1f}",
                 "q75": "{:+.1f}", "n_stations": "{}", "first_year": "{}", "last_year": "{}"},
        unit="%",
        method=Method(name="station_bias", params={"rule": "JJAS with all 122 days present, "
                                                   "unflagged; nearest IMD cell"}),
        sources=[_src_ref("imd"), _src_ref("ghcn")],
        extent=_region_extent("india", f"{min(yrs)}-06-01", f"{max(yrs)}-09-30"),
        caveats=["Indian gauges also feed the IMD grid: this measures point-vs-cell "
                 "representativeness, not independent validation.",
                 "Complete GHCN seasons for India end around 1970, so CHIRPS (from 1981) "
                 "cannot be compared."],
        notability=0.1, chart={"type": "stations"},
    )
    sl = pd.DataFrame([{"station": s["id"], "name": s["name"], "lat": s["lat"],
                        "lon": s["lon"], "bias_pct": s["imd"]["bias_pct"], "r": s["imd"]["r"],
                        "n_years": s["imd"]["n_years"]} for s in d])
    return Built(c, sl, _raw_pointers(["ghcn"]), None)


FC_TRAIN_START = 1951
FC_TEST_START = 1981


def seasonal_forecast(region_id: str) -> Built | None:
    """Ridge-regression JJAS forecast from end-of-May predictors, with walk-forward backtest."""
    oni = composites.parse_oni(config.DATA_DIR / files.ONI.rel)
    dmi = composites.parse_dmi(config.DATA_DIR / files.DMI.rel)
    feat = fcast.build_features(oni, dmi, store.region_series("imd", region_id))
    jjas, prov = _seasonal("imd", region_id)
    feat["jjas_mm"] = jjas
    if CURRENT_YEAR not in feat.index:
        return None
    try:
        res = fcast.walk_forward(feat, CURRENT_YEAR, FC_TRAIN_START, FC_TEST_START)
    except ValueError:
        return None
    nrm = float(jjas.loc[BASE[0]:BASE[1]].mean())
    obs = feat.loc[CURRENT_YEAR, "jjas_mm"]
    top = max(res.beta_std, key=lambda k: abs(res.beta_std[k]))
    skill = 100 * res.msss
    values = {
        "region": store.region(region_id)["name"], "year": CURRENT_YEAR,
        "forecast_pct": _rnd(100 * res.forecast_mm / nrm, 0),
        "lo_pct": _rnd(100 * res.lo_mm / nrm, 0), "hi_pct": _rnd(100 * res.hi_mm / nrm, 0),
        "pi_level": fcast.PI_LEVEL,
        "observed_pct": _rnd(100 * obs / nrm, 0) if np.isfinite(obs) else None,
        "train_start": FC_TRAIN_START, "train_end": CURRENT_YEAR - 1,
        "test_start": FC_TEST_START, "test_end": CURRENT_YEAR - 1, "n_test": res.n_test,
        "msss": _rnd(skill, 1), "skill_abs": _rnd(abs(skill), 1),
        "skill_verb": "beat" if skill >= 0 else "did worse than",
        "r": _rnd(res.r, 2), "hit_rate": _rnd(res.hit_rate, 0),
        "top_predictor": fcast.FEATURE_LABELS[top],
        "forecast_mm": _rnd(res.forecast_mm, 1), "normal_mm": _rnd(nrm, 1),
    }
    outcome = ("The provisional outcome was {observed_pct}% of normal. "
               if values["observed_pct"] is not None else "")
    tmpl = ("Using only what was known before June (spring ENSO, its tendency, the Indian Ocean "
            "Dipole and pre-monsoon rain), a ridge-regression model trained on {train_start}–"
            "{train_end} forecast {region}'s {year} monsoon at {forecast_pct}% of normal "
            "({pi_level}% interval {lo_pct}–{hi_pct}%). " + outcome +
            "Tested year by year on {test_start}–{test_end} with only past data, the model "
            "{skill_verb} a climatology forecast by {skill_abs}% in squared error (correlation "
            "{r}; right tercile in {hit_rate}% of years). Its strongest predictor is "
            "{top_predictor}.")
    c = _finish(
        "forecast", region_id, {"model": "ridge", "features": fcast.FEATURES,
                                "train_start": FC_TRAIN_START, "test_start": FC_TEST_START,
                                "target_year": CURRENT_YEAR}, ["imd", "oni", "dmi"],
        statement_template=tmpl, values=values,
        formats={"forecast_pct": "{:.0f}", "lo_pct": "{:.0f}", "hi_pct": "{:.0f}",
                 "pi_level": "{}", "observed_pct": "{:.0f}", "train_start": "{}",
                 "train_end": "{}", "test_start": "{}", "test_end": "{}", "n_test": "{}",
                 "year": "{}", "msss": "{:+.1f}", "skill_abs": "{:.1f}", "r": "{:.2f}",
                 "hit_rate": "{:.0f}", "forecast_mm": "{:.1f}", "normal_mm": "{:.1f}"},
        unit="% of normal",
        method=Method(name="ridge_forecast",
                      params={"features": fcast.FEATURES, "lambdas": list(fcast.LAMBDAS),
                              "lambda_selection": "closed-form leave-one-out on training years",
                              "train_start": FC_TRAIN_START, "test_start": FC_TEST_START,
                              "target_year": CURRENT_YEAR, "baseline": list(BASE),
                              "pi_level": fcast.PI_LEVEL, "min_train": 25,
                              "chosen_lambda": res.lam,
                              "beta_std_mm": {k: round(v, 2) for k, v in res.beta_std.items()},
                              "rmse_model_mm": round(res.rmse_model, 1),
                              "rmse_climatology_mm": round(res.rmse_clim, 1)},
                      references=[REFS["ridge"], REFS["enso"], "Saji et al. (1999)"]),
        sources=[_src_ref("imd", provisional=CURRENT_YEAR in prov), _src_ref("oni"),
                 _src_ref("dmi")],
        extent=_region_extent(region_id, f"{FC_TRAIN_START}-03-01", f"{CURRENT_YEAR}-09-30"),
        provisional=CURRENT_YEAR in prov,
        caveats=["Statistical forecast from four predictors; not IMD's operational forecast.",
                 "Interval from the empirical spread of backtest errors.",
                 "Observed value for the current year is provisional (IMD real-time grids)."],
        notability=max(res.msss, 0.0) * 4,
        chart={"type": "forecast", "target_year": CURRENT_YEAR, "lo_mm": res.lo_mm,
               "hi_mm": res.hi_mm},
    )
    sl = res.table.reset_index().rename(columns={"jjas_mm": "jjas_total_mm"})
    return Built(c, sl, _raw_pointers(["imd"], list(range(FC_TRAIN_START, CURRENT_YEAR + 1)))
                 + _raw_pointers(["oni", "dmi"]), _mask_frame(region_id, ["imd"]))


BUILDERS: list[tuple[str, Callable[[str], Built | None]]] = [
    ("season_status", season_status),
    ("season_rank", season_rank),
    ("season_consensus", season_consensus),
    ("trend", long_trend),
    ("trend_consensus", trend_consensus),
    ("extremes_trend", extremes_trend),
    ("onset_trend", onset_trend),
    ("enso_elnino", lambda r: teleconnection(r, "enso", 0)),
    ("enso_lanina", lambda r: teleconnection(r, "enso", 1)),
    ("iod_pos", lambda r: teleconnection(r, "iod", 0)),
    ("iod_neg", lambda r: teleconnection(r, "iod", 1)),
    ("spi", spi_status),
    ("extreme_event", extreme_event),
    ("forecast", seasonal_forecast),
]


def build_all() -> list[Built]:
    out: list[Built] = []
    for r in store.regions():
        for name, fn in BUILDERS:
            try:
                b = fn(r["id"])
            except Exception:  # noqa: BLE001 - one failing claim must not stop the build
                log.exception("claim %s for %s failed", name, r["id"])
                continue
            if b is not None:
                out.append(b)
        log.info("claims for %s: %d total so far", r["id"], len(out))
    sc = station_check()
    if sc:
        out.append(sc)
    return out


def run_all() -> int:
    from rainfall import ledger
    from rainfall.claims import bundle
    from rainfall.stories import engine

    built = build_all()
    bundle.write_all(built)
    ledger.write_claims([b.claim for b in built])
    stories = engine.build_stories([b.claim for b in built])
    ledger.write_stories(stories)
    ledger.write_reference_tables()
    return len(built)
