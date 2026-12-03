"""Build analysis-ready Zarr stores on the common IMD 0.25° grid.

Outputs (data/zarr/):
  imd_daily.zarr      pr [mm/day]                    (time=day)
  imd_monthly.zarr    pr [mm/day mean rate], pr_total [mm], n_valid_days
  chirps_v3_monthly.zarr  pr [mm/day mean rate], pr_total [mm], coverage [0-1]

Every store carries provenance attrs: source metadata, the manifest digest of
the raw files it was built from, build time and code version.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config, provenance
from rainfall.grids import IMD_025, GridSpec
from rainfall.harmonise.regrid import ConservativeRegridder
from rainfall.ingest import chirps, imd
from rainfall.sources import CHIRPS_V3, IMD, SourceInfo

log = logging.getLogger(__name__)


def code_version() -> str:
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=config.REPO_ROOT,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain", "--", "backend/rainfall"],
            capture_output=True,
            text=True,
            cwd=config.REPO_ROOT,
        ).stdout
        return sha + ("+dirty" if dirty.strip() else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _attrs(
    src: SourceInfo, entries: list[provenance.ManifestEntry], grid: GridSpec, **extra: Any
) -> dict[str, Any]:
    return {
        "source": json.dumps(src.model_dump()),
        "source_id": src.id,
        "raw_files": len(entries),
        "raw_manifest_digest": provenance.digest(entries),
        "grid": grid.name,
        "built_at": provenance.utc_now(),
        "code_version": code_version(),
        **extra,
    }


def _write(ds: xr.Dataset, path: Path, *, mode: str, append_dim: str | None = None) -> None:
    kw: dict[str, Any] = {"mode": mode, "consolidated": False, "zarr_format": 3}
    if append_dim:
        kw["append_dim"] = append_dim
    ds.to_zarr(path, **kw)


def build_imd_daily(
    years: list[int], out: Path | None = None, data_dir: Path | None = None
) -> Path:
    data_dir = data_dir or config.DATA_DIR
    out = out or config.ZARR_DIR / "imd_daily.zarr"
    manifest = provenance.load(imd.SOURCE)
    entries = []
    for y in years:
        e = manifest.get(imd.archive_relpath(y))
        if e is None or not provenance.verify(e, data_dir):
            raise FileNotFoundError(f"IMD {y}: raw file missing or checksum mismatch; ingest first")
        entries.append(e)
    if out.exists():
        shutil.rmtree(out)
    # Appending replaces store attrs with the appended dataset's, so every chunk carries them.
    attrs = _attrs(
        IMD,
        entries,
        IMD_025,
        day_boundary="03 UTC (IMD rainfall day)",
        period=f"{years[0]}-{years[-1]}",
    )
    for i, (y, e) in enumerate(zip(years, entries, strict=True)):
        da = imd.read_year(data_dir / e.local_path, y)
        fails = imd.check_geometry(da)
        if fails:
            raise ValueError(f"IMD {y} geometry check failed: " + "; ".join(fails))
        ds = da.to_dataset().chunk({"time": 366, "lat": -1, "lon": -1})
        ds.attrs = attrs
        if i == 0:
            _write(ds, out, mode="w")
        else:
            _write(ds, out, mode="a", append_dim="time")
        log.info("IMD daily: wrote %s", y)
    return out


def build_imd_monthly(daily: Path | None = None, out: Path | None = None) -> Path:
    daily = daily or config.ZARR_DIR / "imd_daily.zarr"
    out = out or config.ZARR_DIR / "imd_monthly.zarr"
    d = xr.open_zarr(daily, consolidated=False)
    pr = d["pr"]
    g = pr.resample(time="MS")
    n_valid = pr.notnull().resample(time="MS").sum().astype(np.int16)
    total = g.sum(skipna=True)
    days = xr.DataArray(pr["time"].dt.days_in_month.resample(time="MS").first())
    ds = xr.Dataset(
        {
            "pr": (g.mean(skipna=True))
            .astype(np.float32)
            .assign_attrs(units="mm/day", long_name="monthly mean daily rainfall"),
            "pr_total": total.where(n_valid == days)
            .astype(np.float32)
            .assign_attrs(units="mm", long_name="monthly total (NaN unless every day is valid)"),
            "n_valid_days": n_valid.assign_attrs(long_name="number of valid days in month"),
        }
    )
    ds["pr"] = ds["pr"].where(n_valid == days)
    ds.attrs = {
        **d.attrs,
        "derived_from": "imd_daily.zarr",
        "built_at": provenance.utc_now(),
        "code_version": code_version(),
    }
    if out.exists():
        shutil.rmtree(out)
    _write(ds.chunk({"time": 120, "lat": -1, "lon": -1}).compute(), out, mode="w")
    return out


def build_chirps_monthly(
    months: list[tuple[int, int]],
    out: Path | None = None,
    data_dir: Path | None = None,
    min_coverage: float = 0.5,
) -> Path:
    data_dir = data_dir or config.DATA_DIR
    out = out or config.ZARR_DIR / "chirps_v3_monthly.zarr"
    manifest = provenance.load(chirps.SOURCE)
    entries, totals, covs = [], [], []
    rg: ConservativeRegridder | None = None
    for y, m in months:
        e = manifest.get(chirps.relpath(y, m, "india"))
        if e is None or not provenance.verify(e, data_dir):
            raise FileNotFoundError(f"CHIRPS {y}-{m:02d}: raw subset missing or checksum mismatch")
        entries.append(e)
        da = chirps.read_month(data_dir / e.local_path, y, m)
        if rg is None:
            rg = ConservativeRegridder.from_coords(da["lon"].values, da["lat"].values, IMD_025)
        v, c = rg.regrid(da.values[0], min_coverage)
        totals.append(v.astype(np.float32))
        covs.append(c.astype(np.float32))
    times = pd.DatetimeIndex([pd.Timestamp(year=y, month=m, day=1) for y, m in months])
    total = np.stack(totals)
    days = times.days_in_month.to_numpy()[:, None, None]
    coords = {"time": times, "lat": IMD_025.lat, "lon": IMD_025.lon}
    dims = ("time", "lat", "lon")
    ds = xr.Dataset(
        {
            "pr": (
                dims,
                (total / days).astype(np.float32),
                {"units": "mm/day", "long_name": "monthly mean daily precipitation"},
            ),
            "pr_total": (dims, total, {"units": "mm", "long_name": "monthly total precipitation"}),
            "coverage": (dims, np.stack(covs), {"long_name": "fraction of cell with valid CHIRPS"}),
        },
        coords=coords,
    )
    ds.attrs = _attrs(
        CHIRPS_V3,
        entries,
        IMD_025,
        regridding=f"first-order conservative 0.05°→0.25°, min_coverage={min_coverage}",
        unit_conversion="mm/month ÷ days in month → mm/day",
        period=f"{months[0][0]}-{months[0][1]:02d}..{months[-1][0]}-{months[-1][1]:02d}",
    )
    if out.exists():
        shutil.rmtree(out)
    _write(ds.chunk({"time": 120, "lat": -1, "lon": -1}), out, mode="w")
    return out
