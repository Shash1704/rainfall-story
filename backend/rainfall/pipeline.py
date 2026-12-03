"""Precompute derived products from the harmonised stores (``make precompute``).

Writes to data/derived/:
  region_monthly.nc      (source, region, time) area-mean monthly totals [mm]
  region_daily_imd.nc    (region, time) IMD area-mean daily rainfall [mm/day]
  imd_etccdi_cells.zarr  ETCCDI annual indices per land cell (IMD, 1901–2025)
  region_etccdi.nc       region means of the ETCCDI indices
  region_onset.nc        onset/withdrawal per region and year (IMD)
  maps.zarr              per-cell trend, GEV and composite maps
  stations.json          GHCN station vs grid comparison
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config, provenance, store
from rainfall.analysis import climatology, composites, etccdi, gev, onset, trend
from rainfall.ingest import files

log = logging.getLogger(__name__)


def _weights_matrix() -> tuple[np.ndarray, np.ndarray, list[str]]:
    """(land cell flat index, W[cells, regions] normalised, region ids)."""
    rds = store.regions_ds()
    land = store.land_mask().values.ravel()
    idx = np.nonzero(land)[0]
    w = store.weights().values.ravel()[idx]
    m = rds["mask"].values.reshape(rds.sizes["region"], -1)[:, idx].T.astype(float)
    wm = m * w[:, None]
    return idx, wm / wm.sum(axis=0, keepdims=True), [str(r) for r in rds["region"].values]


def _strict_region_mean(x: np.ndarray, wm: np.ndarray) -> np.ndarray:
    """x (T, cells) -> (T, R); NaN for a region if any of its cells is NaN."""
    ok = np.isfinite(x)
    out = np.where(ok, x, 0.0) @ wm
    bad = (~ok).astype(float) @ (wm > 0).astype(float)
    return np.where(bad > 0, np.nan, out)


MIN_REGION_COVERAGE = 0.95


def build_region_monthly() -> Path:
    """Area-mean monthly totals per source and region.

    Each source gets a fixed footprint: the region's land cells where that source is
    valid in >= 99% of its months. If the footprint covers < 95% of the region's area
    the source is not used for that region (NaN). Within the footprint the mean is
    strict (NaN if any footprint cell is missing that month).
    """
    idx, _, rids = _weights_matrix()
    rds = store.regions_ds()
    w = store.weights().values.ravel()[idx]
    m = rds["mask"].values.reshape(rds.sizes["region"], -1)[:, idx].T.astype(float)
    arrays, coverage = {}, {}
    prov = None
    for src in store.MONTHLY_SOURCES:
        if not store.zarr_path(store.MONTHLY_SOURCES[src]["zarr"]).exists():
            log.warning("skip %s: not built", src)
            continue
        ds = store.monthly(src)
        x = ds["pr_total"].values.reshape(ds.sizes["time"], -1)[:, idx]
        valid = np.isfinite(x).mean(axis=0) >= 0.99
        wm = m * (w * valid)[:, None]
        cov = wm.sum(axis=0) / (m * w[:, None]).sum(axis=0)
        wm = wm / np.where(wm.sum(axis=0) > 0, wm.sum(axis=0), 1.0)
        r = _strict_region_mean(np.where(valid, x, 0.0), wm)
        r[:, cov < MIN_REGION_COVERAGE] = np.nan
        arrays[src] = pd.DataFrame(r, index=pd.DatetimeIndex(ds.time.values), columns=rids)
        coverage[src] = cov
        if src == "imd":
            prov = pd.Series(ds["provisional"].values, index=pd.DatetimeIndex(ds.time.values))
    t = pd.DatetimeIndex(sorted(set().union(*[set(a.index) for a in arrays.values()])))
    cube = np.stack([arrays[s].reindex(t).values.T for s in arrays])
    assert prov is not None
    out = xr.Dataset(
        {"pr_total": (("source", "region", "time"), cube.astype(np.float32), {"units": "mm"}),
         "coverage": (("source", "region"), np.stack([coverage[s] for s in arrays])),
         "provisional": ("time", prov.reindex(t, fill_value=False).values.astype(bool))},
        coords={"source": list(arrays), "time": t, "region": rids})
    out.attrs = {"method": "area-weighted (cos-lat cell area) mean over each source's footprint "
                 "(cells valid in >= 99% of months); source dropped for a region if footprint "
                 f"< {MIN_REGION_COVERAGE:.0%} of region area; NaN if any footprint cell missing",
                 "built_at": provenance.utc_now()}
    p = store.derived_dir() / "region_monthly.nc"
    out.to_netcdf(p)
    store.region_monthly.cache_clear()
    return p


def _imd_daily_land() -> tuple[np.ndarray, pd.DatetimeIndex, np.ndarray]:
    d = store.open_zarr("imd_daily.zarr")
    land = store.land_mask().values.ravel()
    idx = np.nonzero(land)[0]
    vals = []
    for y in range(int(d.time.dt.year.min()), int(d.time.dt.year.max()) + 1):
        a = d["pr"].sel(time=str(y)).values
        vals.append(a.reshape(a.shape[0], -1)[:, idx])
    return np.concatenate(vals), pd.DatetimeIndex(d.time.values), idx


def build_daily_products() -> None:
    x, t, idx = _imd_daily_land()
    log.info("IMD daily land matrix %s", x.shape)
    _, wm, rids = _weights_matrix()
    rd = _strict_region_mean(x, wm)
    rdaily = xr.DataArray(rd.astype(np.float32), dims=("time", "region"),
                          coords={"time": t, "region": rids}, name="pr")
    rdaily.to_netcdf(store.derived_dir() / "region_daily_imd.nc")

    # ETCCDI per land cell
    da = xr.DataArray(x, dims=("time", "cell"), coords={"time": t, "cell": idx})
    ind = etccdi.annual_indices(da)
    more = _count_indices(da)
    ind = ind.merge(more)
    p = store.derived_dir() / "imd_etccdi_cells.zarr"
    if p.exists():
        shutil.rmtree(p)
    ind.astype(np.float32).to_zarr(p, mode="w", consolidated=False, zarr_format=3)
    # region means of indices (strict)
    reg = {}
    for k in ind.data_vars:
        reg[k] = (("year", "region"), _strict_region_mean(ind[k].values, wm).astype(np.float32),
                  {"units": ind[k].attrs.get("units", "")})
    xr.Dataset(reg, coords={"year": ind.year.values, "region": rids}).to_netcdf(
        store.derived_dir() / "region_etccdi.nc")

    # Onset/withdrawal from region-mean daily series
    ow = onset.onset_withdrawal(rdaily)
    ow.to_netcdf(store.derived_dir() / "region_onset.nc")

    # GEV (MLE) of Rx1day per cell, 1901–2025, for the 100-year return-level map
    rx = ind["Rx1day"].values
    rl100 = np.full(rx.shape[1], np.nan)
    xi = np.full(rx.shape[1], np.nan)
    for j in range(rx.shape[1]):
        col = rx[:, j]
        col = col[np.isfinite(col)]
        if col.size >= 30:
            try:
                f = gev.fit_gev(col)
                rl100[j], xi[j] = f.return_level(100), f.xi
            except (ValueError, RuntimeError, FloatingPointError):
                pass
    _write_cell_maps({"rx1day_rl100": rl100, "rx1day_gev_xi": xi}, idx)


def _count_indices(da: xr.DataArray) -> xr.Dataset:
    """Annual counts: wet days (>=1 mm), R10mm, R20mm (ETCCDI); strict completeness."""
    years = np.unique(da.time.dt.year.values)
    out: dict[str, list[np.ndarray]] = {"WETDAYS": [], "R10mm": [], "R20mm": []}
    for y in years:
        a = da.sel(time=str(y)).values
        complete = np.isfinite(a).all(axis=0)
        for k, thr in (("WETDAYS", 1.0), ("R10mm", 10.0), ("R20mm", 20.0)):
            out[k].append(np.where(complete, (a >= thr).sum(axis=0), np.nan))
    ds = xr.Dataset({k: (("year", "cell"), np.stack(v)) for k, v in out.items()},
                    coords={"year": years, "cell": da.cell.values})
    for k in out:
        ds[k].attrs["units"] = "days"
    return ds


def _write_cell_maps(maps: dict[str, np.ndarray], idx: np.ndarray) -> None:
    from rainfall.grids import IMD_025

    p = store.derived_dir() / "maps.zarr"
    data = {}
    for k, v in maps.items():
        full = np.full(IMD_025.nlat * IMD_025.nlon, np.nan, dtype=np.float32)
        full[idx] = v
        data[k] = (("lat", "lon"), full.reshape(IMD_025.nlat, IMD_025.nlon))
    ds = xr.Dataset(data, coords={"lat": IMD_025.lat, "lon": IMD_025.lon})
    if p.exists():
        ds.to_zarr(p, mode="a", consolidated=False, zarr_format=3)
    else:
        ds.to_zarr(p, mode="w", consolidated=False, zarr_format=3)


def build_trend_maps() -> None:
    """Per-cell JJAS-total trends: IMD 1951–2025 (with FDR) and each source 1981–2025."""
    land = store.land_mask().values.ravel()
    idx = np.nonzero(land)[0]
    maps: dict[str, np.ndarray] = {}
    for src, (y0, y1) in (("imd", (1951, 2025)), ("imd", (1981, 2025)),
                          ("chirps_v3", (1981, 2025)), ("merra2", (1981, 2025))):
        if not store.zarr_path(store.MONTHLY_SOURCES[src]["zarr"]).exists():
            continue
        s = climatology.seasonal_totals(store.monthly(src, include_provisional=False)["pr_total"],
                                        "JJAS").sel(year=slice(y0, y1))
        a = s.values.reshape(s.sizes["year"], -1)[:, idx]
        r = trend.trend_grid(a, s.year.values)
        key = f"jjas_trend_{src}_{y0}_{y1}"
        maps[key] = r["slope"] * 10.0  # mm per decade
        maps[key + "_p"] = r["p_value"]
        maps[key + "_fdr"] = trend.benjamini_hochberg(r["p_value"], q=0.10).astype(float)
    _write_cell_maps(maps, idx)


def build_composite_maps(n_perm: int = 2000) -> None:
    oni = composites.parse_oni(config.DATA_DIR / files.ONI.rel)
    enso = composites.enso_phase_by_year(oni)
    dmi = composites.parse_dmi(config.DATA_DIR / files.DMI.rel)
    iod = composites.iod_phase_by_year(dmi)
    s = climatology.seasonal_totals(store.monthly("imd", include_provisional=False)["pr_total"],
                                    "JJAS").sel(year=slice(1951, 2025))
    nrm = climatology.normal(s)
    dep = climatology.anomalies(s, nrm)["departure_pct"]
    land = store.land_mask().values.ravel()
    idx = np.nonzero(land)[0]
    a = dep.values.reshape(dep.sizes["year"], -1)[:, idx]
    years = dep.year.values
    maps = {}
    for name, phases, ph in (("elnino", enso, "El Niño"), ("lanina", enso, "La Niña"),
                             ("iodpos", iod, "Positive IOD"), ("iodneg", iod, "Negative IOD")):
        lab = np.array([phases.get(int(y)) for y in years])
        r = composites.permutation_composite(a, lab == ph, lab == "Neutral", n_perm=n_perm)
        maps[f"composite_{name}"] = r["difference"]
        maps[f"composite_{name}_p"] = r["p_value"]
        maps[f"composite_{name}_fdr"] = trend.benjamini_hochberg(r["p_value"], 0.10).astype(float)
    _write_cell_maps(maps, idx)


def build_station_check(min_complete_years: int = 10) -> Path:
    """GHCN station JJAS totals vs the containing IMD and CHIRPS cells."""
    from rainfall.ingest.files import india_prcp_stations

    imd_s = climatology.seasonal_totals(store.monthly("imd", include_provisional=False)["pr_total"],
                                        "JJAS")
    ch_s = climatology.seasonal_totals(store.monthly("chirps_v3")["pr_total"], "JJAS")
    land = store.land_mask()
    names = {}
    for line in (config.DATA_DIR / files.GHCN_STATIONS.rel).read_text().splitlines():
        names[line[:11]] = line[41:71].strip()
    out = []
    for sid, lat, lon, _, _ in india_prcp_stations():
        p = config.DATA_DIR / files.ghcn_station_file(sid).rel
        if not p.exists():
            continue
        df = pd.read_csv(p, usecols=["DATE", "PRCP", "PRCP_ATTRIBUTES"], low_memory=False)
        df = df.dropna(subset=["PRCP"])
        # Quality flag is the 2nd comma-separated field of PRCP_ATTRIBUTES; drop flagged values
        qf = df["PRCP_ATTRIBUTES"].astype(str).str.split(",").str[1].fillna("")
        df = df[qf.str.strip() == ""]
        d = pd.to_datetime(df["DATE"])
        mm = df["PRCP"].astype(float).to_numpy() / 10.0  # tenths of mm -> mm
        ser = pd.Series(mm, index=d)
        ser = ser[(ser.index.month >= 6) & (ser.index.month <= 9)]
        counts = ser.groupby(ser.index.year).count()
        tot = ser.groupby(ser.index.year).sum()[counts == 122]
        ij = store.cell_index(lat, lon)
        if ij is None or not bool(land.values[ij]):
            continue
        g = imd_s.isel(lat=ij[0], lon=ij[1]).to_series()
        c = ch_s.isel(lat=ij[0], lon=ij[1]).to_series()
        yrs = sorted(set(tot.index) & set(g.dropna().index))
        if len(yrs) < min_complete_years:
            continue
        st, gi = tot.loc[yrs].to_numpy(), g.loc[yrs].to_numpy()
        rec: dict[str, object] = {
            "id": sid, "name": names.get(sid, sid), "lat": lat, "lon": lon,
            "cell": [float(store.weights().lat[ij[0]]), float(store.weights().lon[ij[1]])],
            "years": [int(y) for y in yrs], "station_jjas_mm": st.round(1).tolist(),
            "imd_cell_jjas_mm": gi.round(1).tolist(),
            "imd": _cmp(gi, st),
        }
        yc = [y for y in yrs if y in c.dropna().index]
        if len(yc) >= min_complete_years:
            sc = tot.loc[yc].to_numpy()
            rec["chirps_v3"] = _cmp(c.loc[yc].to_numpy(), sc)
            rec["chirps_years"] = [int(y) for y in yc]
        out.append(rec)
    path = store.derived_dir() / "stations.json"
    path.write_text(json.dumps({"stations": out, "rule": "JJAS seasons with all 122 daily "
                                "values present and unflagged; units tenths of mm -> mm"}))
    return path


def _cmp(grid: np.ndarray, station: np.ndarray) -> dict[str, float]:
    diff = grid - station
    return {"n_years": int(grid.size), "mean_bias_mm": float(diff.mean()),
            "bias_pct": float(100 * diff.mean() / station.mean()),
            "rmse_mm": float(np.sqrt((diff**2).mean())),
            "r": float(np.corrcoef(grid, station)[0, 1]) if grid.size > 2 else float("nan")}


def run_all() -> None:
    from rainfall import boundaries
    from rainfall.harmonise import extra

    log.info("boundaries (simplified GeoJSON for the flat map)")
    boundaries.build()
    log.info("regions")
    extra.build_regions()
    store.regions_ds.cache_clear()
    for name, fn in (("merra2", extra.build_merra2), ("gpcp", extra.build_gpcp),
                     ("imd 2026", extra.build_imd_2026)):
        try:
            fn()
        except FileNotFoundError as e:
            log.error("%s not built: %s", name, e)
    store.open_zarr.cache_clear()
    log.info("region monthly")
    build_region_monthly()
    log.info("daily products (ETCCDI, onset, GEV)")
    build_daily_products()
    log.info("trend maps")
    build_trend_maps()
    log.info("composite maps")
    build_composite_maps()
    log.info("station check")
    build_station_check()
