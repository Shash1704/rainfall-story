"""Builders for the remaining sources and for region masks.

Outputs (data/zarr/):
  merra2_monthly.zarr        MERRA-2 (POWER) on IMD grid: pr [mm/day], pr_total [mm]
  gpcp_monthly.zarr          GPCP v2.3 on IMD grid (coarse 2.5° source, region-level use)
  gpcp_global_monthly.zarr   GPCP v2.3 native global 2.5° (globe layer)
  imd_2026_daily.zarr        IMD real-time (PROVISIONAL) daily 2026
  imd_2026_monthly.zarr      ... monthly totals of complete months
  regions.zarr               boolean masks (region, lat, lon) + metadata
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import zipfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config, provenance
from rainfall.grids import IMD_025
from rainfall.harmonise.build import _attrs, _write, code_version
from rainfall.harmonise.regrid import ConservativeRegridder
from rainfall.ingest import files, imd, power
from rainfall.sources import REGISTRY

log = logging.getLogger(__name__)


def _monthly_ds(pr_rate: np.ndarray, times: pd.DatetimeIndex, cov: np.ndarray | None = None
                ) -> xr.Dataset:
    days = times.days_in_month.to_numpy()[:, None, None]
    dims = ("time", "lat", "lon")
    v: dict[str, Any] = {
        "pr": (dims, pr_rate.astype(np.float32), {"units": "mm/day"}),
        "pr_total": (dims, (pr_rate * days).astype(np.float32), {"units": "mm"}),
    }
    if cov is not None:
        v["coverage"] = (dims, cov.astype(np.float32), {})
    return xr.Dataset(v, coords={"time": times, "lat": IMD_025.lat, "lon": IMD_025.lon})


def build_merra2(out: Path | None = None) -> Path:
    out = out or config.ZARR_DIR / "merra2_monthly.zarr"
    entries = [e for e in provenance.load(power.SOURCE).values()
               if provenance.verify(e, config.DATA_DIR)]
    if not entries:
        raise FileNotFoundError("no MERRA-2 POWER tiles; run ingest first")
    da = power.read_tiles([config.DATA_DIR / e.local_path for e in entries])
    rg = ConservativeRegridder.from_coords(da.lon.values, da.lat.values, IMD_025)
    v, c = rg.regrid(da.values, min_coverage=0.99)
    ds = _monthly_ds(v, pd.DatetimeIndex(da.time.values), c)
    ds.attrs = _attrs(REGISTRY["merra2"], entries, IMD_025,
                      regridding="first-order conservative 0.5°x0.625° -> 0.25°",
                      native_resolution="0.5° lat x 0.625° lon")
    if out.exists():
        shutil.rmtree(out)
    _write(ds.chunk({"time": 120, "lat": -1, "lon": -1}), out, mode="w")
    return out


def _read_gpcp(path: Path) -> xr.DataArray:
    ds = xr.open_dataset(path, decode_times=False)
    t = pd.Timestamp("1800-01-01") + pd.to_timedelta(ds["time"].values, unit="D")
    da = ds["precip"].assign_coords(time=pd.DatetimeIndex(t).normalize())
    da = da.sortby("lat")
    return da.load()


def build_gpcp() -> tuple[Path, Path]:
    e = provenance.load(files.GPCP.source)[files.GPCP.rel]
    if not provenance.verify(e, config.DATA_DIR):
        raise FileNotFoundError("GPCP raw file missing or modified")
    da = _read_gpcp(config.DATA_DIR / e.local_path)
    glob = da.to_dataset(name="pr")
    glob["pr"].attrs = {"units": "mm/day"}
    glob.attrs = _attrs(REGISTRY["gpcp"], [e], IMD_025, grid_native="2.5° global")
    glob.attrs["grid"] = "gpcp_2.5_global"
    gpath = config.ZARR_DIR / "gpcp_global_monthly.zarr"
    if gpath.exists():
        shutil.rmtree(gpath)
    _write(glob, gpath, mode="w")
    sub = da.sel(lat=slice(0, 45), lon=slice(55, 110))
    rg = ConservativeRegridder.from_coords(sub.lon.values, sub.lat.values, IMD_025)
    v, c = rg.regrid(sub.values, min_coverage=0.99)
    ds = _monthly_ds(v, pd.DatetimeIndex(sub.time.values), c)
    ds.attrs = _attrs(REGISTRY["gpcp"], [e], IMD_025,
                      regridding="first-order conservative 2.5° -> 0.25° (values are blocky; "
                                 "use only for region means)")
    ipath = config.ZARR_DIR / "gpcp_monthly.zarr"
    if ipath.exists():
        shutil.rmtree(ipath)
    _write(ds, ipath, mode="w")
    return gpath, ipath


def build_imd_2026(end: date | None = None) -> tuple[Path, Path]:
    start = date(2026, 1, 1)
    end = end or date(2026, 11, 30)
    man = provenance.load(imd.SOURCE)
    arrs, times, entries = [], [], []
    d = start
    while d <= end:
        e = man.get(imd.realtime_relpath(d))
        if e is not None and provenance.verify(e, config.DATA_DIR):
            arrs.append(imd.read_realtime_day(config.DATA_DIR / e.local_path, d).values[0])
            entries.append(e)
        else:
            arrs.append(np.full((IMD_025.nlat, IMD_025.nlon), np.nan, dtype=np.float32))
        times.append(pd.Timestamp(d))
        d += timedelta(days=1)
    daily = xr.DataArray(np.stack(arrs), dims=("time", "lat", "lon"),
                         coords={"time": pd.DatetimeIndex(times), "lat": IMD_025.lat,
                                 "lon": IMD_025.lon}, name="pr", attrs={"units": "mm/day"})
    attrs = _attrs(REGISTRY["imd"], entries, IMD_025, status="PROVISIONAL real-time analysis",
                   days_present=len(entries), days_requested=len(times))
    dpath = config.ZARR_DIR / "imd_2026_daily.zarr"
    if dpath.exists():
        shutil.rmtree(dpath)
    ds = daily.to_dataset()
    ds.attrs = attrs
    _write(ds, dpath, mode="w")
    # Monthly totals: only months where every day is present (land cells valid).
    nvd = xr.open_zarr(config.ZARR_DIR / "imd_monthly.zarr", consolidated=False)["n_valid_days"]
    land = (nvd.isel(time=-1) > 0).values
    months = pd.date_range(start, end, freq="MS")
    totals = []
    keep = []
    for m in months:
        sl = daily.sel(time=slice(m, m + pd.offsets.MonthEnd(0)))
        if sl.sizes["time"] != m.days_in_month:
            continue
        complete = sl.notnull().all("time").values
        if not complete[land].all():
            log.warning("IMD 2026-%02d incomplete; month excluded", m.month)
            continue
        totals.append(sl.sum("time", min_count=1).where(complete).values)
        keep.append(m)
    t = pd.DatetimeIndex(keep)
    tot = np.stack(totals)
    mds = _monthly_ds(tot / t.days_in_month.to_numpy()[:, None, None], t)
    mds.attrs = attrs
    mpath = config.ZARR_DIR / "imd_2026_monthly.zarr"
    if mpath.exists():
        shutil.rmtree(mpath)
    _write(mds, mpath, mode="w")
    return dpath, mpath


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def build_regions(min_cells: int = 4) -> Path:
    """All-India (IMD land cells) + Indian states/UTs from Natural Earth admin-1."""
    import geopandas as gpd
    import shapely

    e = provenance.load(files.NE_ADMIN1.source)[files.NE_ADMIN1.rel]
    zpath = config.DATA_DIR / e.local_path
    with zipfile.ZipFile(zpath) as z:
        shp = next(n for n in z.namelist() if n.endswith(".shp"))
    gdf = gpd.read_file(f"zip://{zpath}!{shp}")
    ind = gdf[gdf["adm0_a3"] == "IND"].copy()

    land = xr.open_zarr(config.ZARR_DIR / "imd_monthly.zarr", consolidated=False)
    land_mask = (land["n_valid_days"].sel(time=slice("1991", "2020")) > 0).all("time").values
    lon2, lat2 = np.meshgrid(IMD_025.lon, IMD_025.lat)
    masks = [land_mask]
    meta: list[dict[str, Any]] = [{
        "id": "india", "name": "All India", "code": "IN", "kind": "country",
        "iso_3166_2": "IN", "boundary_source": "IMD gridded land mask",
    }]
    for _, r in ind.sort_values("name").iterrows():
        geom = r.geometry
        inside = shapely.contains_xy(geom, lon2, lat2) & land_mask
        if inside.sum() < min_cells:
            cells = [shapely.box(x - .125, y - .125, x + .125, y + .125)
                     for x, y in zip(lon2[land_mask], lat2[land_mask], strict=True)]
            hit = np.array([geom.intersects(c) for c in cells])
            inside = np.zeros_like(land_mask)
            inside[land_mask] = hit
        if inside.sum() == 0:
            continue
        iso = str(r.get("iso_3166_2") or "")
        meta.append({
            "id": _slug(str(r["name"])), "name": str(r["name"]),
            "code": iso.split("-")[-1] if iso else str(r["name"])[:2].upper(),
            "kind": "state", "iso_3166_2": iso, "boundary_source": "Natural Earth 1:10m admin-1",
        })
        masks.append(inside)
    m = np.stack(masks)
    w = IMD_025.cell_area_weights()
    for i, md in enumerate(meta):
        lat_c = float((lat2 * w * m[i]).sum() / (w * m[i]).sum())
        lon_c = float((lon2 * w * m[i]).sum() / (w * m[i]).sum())
        rows, cols = np.nonzero(m[i])
        md.update(n_cells=int(m[i].sum()), centroid=[round(lon_c, 3), round(lat_c, 3)],
                  bbox=[float(IMD_025.lon[cols.min()] - .125),
                        float(IMD_025.lat[rows.min()] - .125),
                        float(IMD_025.lon[cols.max()] + .125),
                        float(IMD_025.lat[rows.max()] + .125)])
    ds = xr.Dataset({"mask": (("region", "lat", "lon"), m)},
                    coords={"region": [md["id"] for md in meta], "lat": IMD_025.lat,
                            "lon": IMD_025.lon})
    ds.attrs = {"regions": json.dumps(meta), "boundary_manifest_sha256": e.sha256,
                "rule": f"cell centre inside polygon and IMD land; regions with < {min_cells} "
                        "centres use any-overlap cells", "built_at": provenance.utc_now(),
                "code_version": code_version()}
    out = config.ZARR_DIR / "regions.zarr"
    if out.exists():
        shutil.rmtree(out)
    _write(ds, out, mode="w")
    return out
