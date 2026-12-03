""""Your place in the record": dynamic claims for one location.

Inside the IMD grid (India land cells) the claims come from the harmonised IMD,
CHIRPS v3 and MERRA-2 stores: the JJAS season, with 2026 provisional.

Anywhere else they come from MERRA-2 daily (NASA POWER point API, fetched now
and saved with a manifest) and GPCP v2.3 monthly. The period is the calendar
year, because the JJAS monsoon season is not meaningful everywhere, and the
latest complete year is used because POWER has no 2026 data.

Each claim gets a reproduce bundle like the precomputed ones. Dynamic claims are
stored in data/dynamic/ (claims) and data/reproduce/dynamic/ (bundles).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config, provenance, store
from rainfall.analysis import climatology, consensus, gev, trend
from rainfall.claims.build import (
    BASE,
    CURRENT_YEAR,
    EXT_START,
    REFS,
    SEASON,
    Built,
    _finish,
    _raw_pointers,
    _rnd,
    _src_ref,
    _suffix,
    p_text,
)
from rainfall.claims.bundle import make_zip
from rainfall.claims.model import AgreementInfo, Claim, Extent, Method
from rainfall.grids import IMD_025
from rainfall.ingest import http, power

log = logging.getLogger(__name__)

RL_PERIODS = (2, 10, 25, 50, 100)
GLOBAL_YEAR = 2025
GLOBAL_START = 1981


def dynamic_dir() -> Path:
    p = config.DATA_DIR / "dynamic"
    p.mkdir(parents=True, exist_ok=True)
    return p


def dynamic_bundle_path(claim_id: str) -> Path:
    p = config.DATA_DIR / "reproduce" / "dynamic"
    p.mkdir(parents=True, exist_ok=True)
    return p / f"{claim_id}.zip"


def save(built: list[Built]) -> list[Claim]:
    for b in built:
        (dynamic_dir() / f"{b.claim.id}.json").write_text(b.claim.model_dump_json())
        dynamic_bundle_path(b.claim.id).write_bytes(make_zip(b))
    return [b.claim for b in built]


def load_dynamic(cid: str) -> Claim | None:
    p = dynamic_dir() / f"{cid}.json"
    return Claim.model_validate_json(p.read_text()) if p.exists() else None


# ------------------------------------------------------------------ helpers
def in_india(lat: float, lon: float) -> tuple[int, int] | None:
    ij = store.cell_index(lat, lon)
    if ij is None or not bool(store.land_mask().values[ij]):
        return None
    return ij


def _point_extent(rid: str, name: str, lat: float, lon: float, half: tuple[float, float],
                  t0: str, t1: str, season: str | None) -> Extent:
    return Extent(region_id=rid, region_name=name,
                  bbox=[lon - half[1], lat - half[0], lon + half[1], lat + half[0]],
                  time=[t0, t1], season=season, point=[lon, lat])


def _status_and_rank(rid: str, name: str, s: pd.Series, year: int, source: str, col: str,
                     season_label: str, ext: Extent, provisional: bool, pv: set[int],
                     raw: list[dict[str, Any]]) -> list[Built]:
    out: list[Built] = []
    if year not in s.index:
        return out
    base = s.loc[BASE[0]:BASE[1]]
    if len(base) < 25:
        return out
    normal, total = float(base.mean()), float(s.loc[year])
    pct = 100 * total / normal
    sl = pd.DataFrame({"year": s.index, col: s.values, "provisional": [y in pv for y in s.index]})
    vals = {"place": name, "season_year": year, "total": _rnd(total), "normal": _rnd(normal),
            "pct_of_normal": _rnd(pct), "departure": _rnd(pct - 100), "season": season_label,
            "baseline_start": BASE[0], "baseline_end": BASE[1]}
    c = _finish(
        "location_status", rid, {"year": year, "col": col, "source": source}, [source],
        statement_template=("At {place}, {season} {season_year} brought {total} mm, "
                            "{pct_of_normal}% of the {baseline_start}–{baseline_end} average of "
                            "{normal} mm."),
        values=vals, formats={"total": "{:,.1f}", "normal": "{:,.1f}", "pct_of_normal": "{:.1f}",
                              "departure": "{:+.1f}", "season_year": "{}",
                              "baseline_start": "{}", "baseline_end": "{}"},
        unit="% of normal", provisional=provisional,
        method=Method(name="pct_of_normal", params={"year": year, "baseline": list(BASE),
                                                    "column": col}),
        sources=[_src_ref(source, provisional=provisional)], extent=ext,
        caveats=(["Single grid cell, not a station: the value is a cell average."]
                 + (["Values for this year are provisional."] if provisional else [])),
        chart={"type": "bars", "x": "year", "y": col, "highlight": year,
               "reference": _rnd(normal)})
    out.append(Built(c, sl, raw))
    r = climatology.rank_in_record(s.values, total)
    driest = r["rank_driest"] <= r["rank_wettest"]
    rank = int(r["rank_driest"] if driest else r["rank_wettest"])
    vals2 = {"place": name, "season_year": year, "rank": rank, "rank_suffix": _suffix(rank),
             "n_years": r["n_years"], "which": "driest" if driest else "wettest",
             "percentile": _rnd(r["percentile"]), "first_year": int(s.index.min()),
             "season": season_label}
    c2 = _finish(
        "location_rank", rid, {"year": year, "col": col, "source": source}, [source],
        statement_template=("Against {n_years} years since {first_year}, {season} "
                            "{season_year} at {place} ranks {rank}{rank_suffix} {which}: as wet "
                            "as or wetter than {percentile}% of them."),
        values=vals2, formats={"percentile": "{:.1f}", "season_year": "{}", "rank": "{}",
                               "n_years": "{}", "first_year": "{}"},
        unit="percentile", provisional=provisional,
        method=Method(name="rank_in_record", params={"year": year, "column": col,
                      "percentile_definition": "100 * share of years <= this year"}),
        sources=[_src_ref(source, provisional=provisional)], extent=ext,
        chart={"type": "rank", "x": "year", "y": col, "highlight": year})
    out.append(Built(c2, sl, raw))
    return out


def _extremes(rid: str, name: str, df: pd.DataFrame, source: str, ext: Extent,
              raw: list[dict[str, Any]]) -> Built | None:
    df = df.dropna()
    if len(df) < 30:
        return None
    rs = {k: trend.mann_kendall_sen(df[k].values, df.year.values)
          for k in ("WETDAYS", "R20mm", "Rx1day")}
    vals = {"place": name, "start_year": int(df.year.min()), "end_year": int(df.year.max()),
            "wet_slope": _rnd(rs["WETDAYS"].slope * 10, 2),
            "wet_p": _rnd(rs["WETDAYS"].p_value, 3), "wet_p_text": p_text(rs["WETDAYS"].p_value),
            "heavy_slope": _rnd(rs["R20mm"].slope * 10, 2),
            "heavy_p": _rnd(rs["R20mm"].p_value, 3), "heavy_p_text": p_text(rs["R20mm"].p_value),
            "rx1_slope": _rnd(rs["Rx1day"].slope * 10, 2),
            "rx1_p": _rnd(rs["Rx1day"].p_value, 3), "rx1_p_text": p_text(rs["Rx1day"].p_value),
            "wet_threshold": 1, "heavy_threshold": 20}
    c = _finish(
        "location_extremes", rid, {"start": vals["start_year"], "end": vals["end_year"]},
        [source],
        statement_template=("At {place} since {start_year}: rainy days (≥ {wet_threshold} mm) "
                            "changed by {wet_slope} per decade (p {wet_p_text}), heavy-rain days "
                            "(≥ {heavy_threshold} mm) by {heavy_slope} per decade (p "
                            "{heavy_p_text}), and the wettest day of the year by {rx1_slope} mm "
                            "per decade (p {rx1_p_text})."),
        values=vals, formats={"wet_slope": "{:+.2f}", "heavy_slope": "{:+.2f}",
                              "rx1_slope": "{:+.2f}", "wet_p": "{:.3f}", "heavy_p": "{:.3f}",
                              "rx1_p": "{:.3f}", "start_year": "{}", "end_year": "{}",
                              "wet_threshold": "{}", "heavy_threshold": "{}"},
        unit="days/decade; mm/decade",
        method=Method(name="etccdi_trends", alpha=0.05,
                      params={"indices": ["WETDAYS", "R20mm", "Rx1day"], "slope_scale": 10,
                              "start": vals["start_year"], "end": vals["end_year"]},
                      references=[REFS["etccdi"], REFS["mk"]]),
        sources=[_src_ref(source)], extent=ext,
        caveats=["Complete calendar years only; one grid cell."],
        chart={"type": "dual_line", "x": "year", "series": ["WETDAYS", "R20mm"]})
    return Built(c, df.reset_index(drop=True), raw)


def _return_levels(rid: str, name: str, am: pd.Series, source: str, ext: Extent,
                   raw: list[dict[str, Any]]) -> Built | None:
    am = am.dropna()
    if len(am) < 30:
        return None
    fit, rls = gev.return_levels(am.values, RL_PERIODS, n_boot=500)
    vals: dict[str, Any] = {"place": name, "start_year": int(am.index.min()),
                            "end_year": int(am.index.max()), "n_years": int(am.size),
                            "conf": 95, "record_max": _rnd(float(am.max()), 1),
                            "record_year": int(am.idxmax())}
    fmts = {"start_year": "{}", "end_year": "{}", "n_years": "{}", "conf": "{}",
            "record_max": "{:.1f}", "record_year": "{}"}
    for r in rls:
        k = f"rl{int(r.period_years)}"
        vals[k], vals[k + "_lo"], vals[k + "_hi"] = (_rnd(r.value, 1), _rnd(r.ci[0], 1),
                                                    _rnd(r.ci[1], 1))
        fmts.update({k: "{:.1f}", k + "_lo": "{:.1f}", k + "_hi": "{:.1f}"})
    c = _finish(
        "location_return_levels", rid, {"start": vals["start_year"], "end": vals["end_year"]},
        [source],
        statement_template=("At {place}, a GEV fit to {n_years} annual wettest days "
                            "({start_year}–{end_year}) gives a {p10}-year day of {rl10} mm and a "
                            "{p100}-year day of {rl100} mm ({conf}% bootstrap CI {rl100_lo} to "
                            "{rl100_hi} mm); the wettest day on record was {record_max} mm in "
                            "{record_year}."),
        values={**vals, "p10": 10, "p100": 100},
        formats={**fmts, "p10": "{}", "p100": "{}"},
        unit="mm/day",
        method=Method(name="gev_return_levels",
                      params={"periods": list(RL_PERIODS), "n_boot": 500, "seed": 20261203,
                              "fit": fit.as_dict()},
                      ci=[vals["rl100_lo"], vals["rl100_hi"]], references=[REFS["gev"]]),
        sources=[_src_ref(source)], extent=ext,
        caveats=["Return levels beyond about twice the record length are highly uncertain."],
        chart={"type": "return_levels", "x": "year", "y": "annual_max_mm"})
    return Built(c, pd.DataFrame({"year": am.index, "annual_max_mm": am.values}), raw)


def _consensus(rid: str, name: str, series: dict[str, pd.Series], year: int, ext: Extent,
               season_label: str, raw: list[dict[str, Any]]) -> Built | None:
    z, totals, rows = {}, {}, []
    for s, ser in series.items():
        if year not in ser.index:
            continue
        b = ser.loc[BASE[0]:BASE[1]]
        if len(b) < 25:
            continue
        mu, sd, t = float(b.mean()), float(b.std(ddof=1)), float(ser.loc[year])
        z[s], totals[s] = (t - mu) / sd, t
        rows.append({"source": s, "total_mm": t, "normal_mm": mu, "std_mm": sd,
                     "z": (t - mu) / sd, "pct_of_normal": 100 * t / mu})
    if len(z) < 2:
        return None
    ag = consensus.agreement(z, totals)
    labels = {"imd": "IMD", "chirps_v3": "CHIRPS v3", "merra2": "MERRA-2", "gpcp": "GPCP v2.3"}
    n_agree = sum(1 for c in ag.categories.values() if c == ag.modal_category)
    vals = {"place": name, "season_year": year, "n_agree": n_agree, "n_sources": len(z),
            "category": ag.modal_category, "score": ag.score, "label": ag.label,
            "score_max": 100, "season": season_label}
    c = _finish(
        "location_consensus", rid, {"year": year}, list(z),
        statement_template=("{n_agree} of {n_sources} datasets put {season} {season_year} at "
                            "{place} in the same '{category}' tercile of their own baseline "
                            "seasons; agreement {score} of "
                            "{score_max} ({label})."),
        values=vals, formats={"score": "{:.0f}", "season_year": "{}", "n_agree": "{}",
                              "n_sources": "{}", "score_max": "{}"},
        unit="agreement score (0–100)", provisional=any(s == "imd" and year >= 2026 for s in z),
        method=Method(name="agreement_v1", params={"year": year, "baseline": list(BASE),
                                                   "tercile_z": consensus.TERCILE_Z}),
        sources=[_src_ref(s, provisional=(s == "imd" and year >= 2026)) for s in z],
        agreement=AgreementInfo(score=ag.score, label=ag.label,
                                sources_compared=[labels[s] for s in z],
                                sign_agreement=f"{n_agree}/{len(z)}",
                                components={"category_agreement": ag.category_agreement,
                                            "cv": ag.cv,
                                            "categories": {labels[k]: v
                                                           for k, v in ag.categories.items()}}),
        extent=ext, chart={"type": "sources", "x": "source", "y": "pct_of_normal"})
    return Built(c, pd.DataFrame(rows), raw)


# ------------------------------------------------------------------ India (IMD grid)
def _cell_jjas(source: str, i: int, j: int) -> pd.Series:
    da = store.monthly(source)["pr_total"][:, i, j].load()
    tot = climatology.seasonal_totals(da, SEASON).to_series().dropna()
    tot.index = tot.index.astype(int)
    return tot.astype(float)


def build_india(lat: float, lon: float, ij: tuple[int, int]) -> list[Built]:
    i, j = ij
    clat, clon = float(IMD_025.lat[i]), float(IMD_025.lon[j])
    rid = f"cell:{clat:.2f},{clon:.2f}"
    name = f"{clat:.2f}°N, {clon:.2f}°E"
    half = (0.125, 0.125)
    ext = _point_extent(rid, name, clat, clon, half, "1901-06-01", f"{CURRENT_YEAR}-09-30",
                        SEASON)
    imd = _cell_jjas("imd", i, j)
    raw = _raw_pointers(["imd"], list(range(1901, CURRENT_YEAR + 1)))
    out = _status_and_rank(rid, name, imd, CURRENT_YEAR, "imd", "jjas_total_mm",
                           "the June–September monsoon of", ext, True, {CURRENT_YEAR}, raw)
    series = {"imd": imd}
    for s in ("chirps_v3", "merra2"):
        try:
            series[s] = _cell_jjas(s, i, j)
        except store.SourceUnavailableError:
            continue
    yr = max((y for y in (CURRENT_YEAR, 2025) if sum(y in v.index for v in series.values()) >= 2),
             default=None)
    if yr is not None:
        b = _consensus(rid, name, series, yr, ext, "the June–September monsoon of",
                       _raw_pointers([s for s in series if yr in series[s].index],
                                     list(range(BASE[0], yr + 1))))
        if b:
            out.append(b)
    ix = xr.open_zarr(store.derived_dir() / "imd_etccdi_cells.zarr", consolidated=False)
    flat = int(i * IMD_025.nlon + j)
    if flat in ix.cell.values:
        cell = ix.sel(cell=flat)[["WETDAYS", "R20mm", "Rx1day"]].load().to_dataframe()
        cell = cell.drop(columns=[c for c in cell.columns if c == "cell"]).reset_index()
        ext_y = _point_extent(rid, name, clat, clon, half, f"{EXT_START}-01-01", "2025-12-31",
                              "ANN")
        e = _extremes(rid, name, cell[cell.year >= EXT_START][["year", "WETDAYS", "R20mm",
                                                               "Rx1day"]], "imd", ext_y, raw)
        if e:
            out.append(e)
        ext_r = _point_extent(rid, name, clat, clon, half, "1901-01-01", "2025-12-31", "ANN")
        r = _return_levels(rid, name, cell.set_index("year")["Rx1day"], "imd", ext_r, raw)
        if r:
            out.append(r)
    return out


# ------------------------------------------------------------------ anywhere (POWER + GPCP)
def _power_daily(lat: float, lon: float) -> tuple[pd.Series, list[dict[str, Any]]]:
    clat, clon = power.merra2_cell_bounds(lat, lon)
    rel = f"raw/merra2_power/points/daily_{clat:.3f}_{clon:.4f}_{GLOBAL_START}_{GLOBAL_YEAR}.json"
    url = power.point_daily_url(clat, clon, f"{GLOBAL_START}0101", f"{GLOBAL_YEAR}1231")
    existing = provenance.load(power.SOURCE).get(rel)
    if existing and provenance.verify(existing, config.DATA_DIR):
        e = existing
    else:
        d = http.fetch(url, config.DATA_DIR / rel, timeout=300)
        e = provenance.ManifestEntry(
            source=power.SOURCE, dataset="MERRA-2 PRECTOTCORR via NASA POWER (daily, point)",
            version="POWER API v2.x / MERRA-2", url=url, request={"method": "GET"},
            local_path=rel, bytes=d.bytes, sha256=d.sha256, accessed=provenance.utc_now(),
            remote=d.remote)
        provenance.append(e)
    s = power.parse_point_daily(json.loads((config.DATA_DIR / rel).read_text()))
    ptr = {"source": "merra2", "url": e.url, "request": e.request, "local_path": e.local_path,
           "sha256": e.sha256, "bytes": e.bytes, "accessed": e.accessed}
    return s, [ptr]


def _gpcp_annual(lat: float, lon: float) -> tuple[pd.Series, list[dict[str, Any]], float, float]:
    ds = store.open_zarr("gpcp_global_monthly.zarr")
    lon360 = lon % 360 if float(ds.lon.min()) >= 0 else lon
    cell = ds["pr"].sel(lat=lat, lon=lon360, method="nearest").load()
    tot = (cell * cell.time.dt.days_in_month).to_series()
    cnt = tot.groupby(tot.index.year).count()
    ann = tot.groupby(tot.index.year).sum()[cnt == 12].astype(float)
    ptrs = [{"source": "gpcp", "url": e.url, "local_path": e.local_path, "sha256": e.sha256,
             "bytes": e.bytes, "accessed": e.accessed} for e in provenance.load("gpcp").values()]
    return ann, ptrs, float(cell.lat), float(cell.lon)


def build_global(lat: float, lon: float) -> list[Built]:
    daily, raw = _power_daily(lat, lon)
    clat, clon = power.merra2_cell_bounds(lat, lon)
    rid = f"point:{clat:.2f},{clon:.3f}"
    ns, ew = ("N" if clat >= 0 else "S"), ("E" if clon >= 0 else "W")
    name = f"{abs(clat):.2f}°{ns}, {abs(clon):.2f}°{ew}"
    half = (power.DLAT / 2, power.DLON / 2)
    days = daily.groupby(daily.index.year)
    n_cal = pd.Series({y: 366 if pd.Timestamp(f"{y}-12-31").dayofyear == 366 else 365
                       for y in days.size().index})
    full_years = n_cal.index[days.count().reindex(n_cal.index).values == n_cal.values]
    ann = days.sum().loc[full_years].astype(float)
    ext = _point_extent(rid, name, clat, clon, half, f"{GLOBAL_START}-01-01",
                        f"{GLOBAL_YEAR}-12-31", "ANN")
    out = _status_and_rank(rid, name, ann, GLOBAL_YEAR, "merra2", "annual_total_mm",
                           "the calendar year", ext, False, set(), raw)
    g_ann, g_raw, _, _ = _gpcp_annual(clat, clon)
    b = _consensus(rid, name, {"merra2": ann, "gpcp": g_ann}, GLOBAL_YEAR, ext,
                   "the calendar year", raw + g_raw)
    if b:
        out.append(b)
    d = daily[daily.index.year.isin(full_years)]
    g = d.groupby(d.index.year)
    ix = pd.DataFrame({"year": g.size().index, "WETDAYS": g.apply(lambda x: (x >= 1).sum()).values,
                       "R20mm": g.apply(lambda x: (x >= 20).sum()).values,
                       "Rx1day": g.max().values}).astype({"year": int})
    e = _extremes(rid, name, ix, "merra2", ext, raw)
    if e:
        out.append(e)
    r = _return_levels(rid, name, ix.set_index("year")["Rx1day"], "merra2", ext, raw)
    if r:
        out.append(r)
    return out


def build(lat: float, lon: float) -> dict[str, Any]:
    """All location claims for (lat, lon); saves claims and bundles; returns a summary."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("lat/lon out of range")
    ij = in_india(lat, lon)
    built = build_india(lat, lon, ij) if ij else build_global(lat, lon)
    claims = save(built)
    return {"lat": lat, "lon": lon, "domain": "imd_grid" if ij else "global",
            "claims": [c.model_dump() | {"statement": c.render()} for c in claims]}


# ------------------------------------------------------------------ bounding box (IMD grid)
def _bbox_jjas(source: str, bbox: tuple[float, float, float, float]) -> pd.Series | None:
    """Area-weighted JJAS totals over the land cells in bbox where `source` is valid in
    >= 99% of months; NaN for a month if any footprint cell is missing (strict mean)."""
    x0, y0, x1, y1 = bbox
    lat, lon = IMD_025.lat, IMD_025.lon
    sel = (store.land_mask().values & ((lat >= y0) & (lat <= y1))[:, None]
           & ((lon >= x0) & (lon <= x1))[None, :])
    if sel.sum() < 4:
        return None
    ds = store.monthly(source)
    x = ds["pr_total"].values[:, sel]
    foot = np.isfinite(x).mean(axis=0) >= 0.99
    w = store.weights().values[sel]
    if (w[foot].sum() / w.sum()) < 0.95:
        return None
    x, w = x[:, foot], w[foot] / w[foot].sum()
    ok = np.isfinite(x).all(axis=1)
    m = pd.Series(np.where(ok, np.nan_to_num(x) @ w, np.nan),
                  index=pd.DatetimeIndex(ds.time.values))
    m = m[m.index.month.isin((6, 7, 8, 9))]
    cnt = m.groupby(m.index.year).count()
    tot = m.groupby(m.index.year).sum()[cnt == 4]
    tot.index = tot.index.astype(int)
    return tot.astype(float)


def build_bbox_consensus(bbox: tuple[float, float, float, float],
                         year: int = CURRENT_YEAR) -> Claim | None:
    x0, y0, x1, y1 = bbox
    rid = f"bbox:{x0:.2f},{y0:.2f},{x1:.2f},{y1:.2f}"
    name = f"the box {y0:.2f}–{y1:.2f}°N, {x0:.2f}–{x1:.2f}°E"
    series = {}
    for s in ("imd", "chirps_v3", "merra2"):
        try:
            ser = _bbox_jjas(s, bbox)
        except store.SourceUnavailableError:
            continue
        if ser is not None:
            series[s] = ser
    ext = Extent(region_id=rid, region_name=name, bbox=[x0, y0, x1, y1],
                 time=[f"{BASE[0]}-06-01", f"{year}-09-30"], season=SEASON)
    b = _consensus(rid, name, series, year, ext, "the June–September monsoon of",
                   _raw_pointers([s for s in series if year in series[s].index],
                                 list(range(BASE[0], year + 1))))
    if b is None:
        return None
    return save([b])[0]
