"""Read-only access to harmonised and derived data (used by pipeline and API)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config
from rainfall.grids import IMD_025

# Monthly sources on the IMD grid. "cell": usable per 0.25° cell; else region-only.
MONTHLY_SOURCES: dict[str, dict[str, Any]] = {
    "imd": {"zarr": "imd_monthly.zarr", "cell": True, "label": "IMD"},
    "chirps_v3": {"zarr": "chirps_v3_monthly.zarr", "cell": True, "label": "CHIRPS v3"},
    "merra2": {"zarr": "merra2_monthly.zarr", "cell": True, "label": "MERRA-2"},
    "gpcp": {"zarr": "gpcp_monthly.zarr", "cell": False, "label": "GPCP v2.3"},
}
GPCP_MIN_CELLS = 400  # ~4 GPCP 2.5° cells; smaller regions don't use GPCP


class SourceUnavailableError(RuntimeError):
    def __init__(self, source: str, reason: str) -> None:
        super().__init__(f"{source}: {reason}")
        self.source = source
        self.reason = reason


def zarr_path(name: str) -> Path:
    return config.ZARR_DIR / name


def derived_dir() -> Path:
    p = config.DATA_DIR / "derived"
    p.mkdir(parents=True, exist_ok=True)
    return p


@lru_cache(maxsize=32)
def open_zarr(name: str) -> xr.Dataset:
    p = zarr_path(name)
    if not p.exists():
        raise SourceUnavailableError(name, "store not built (run make precompute)")
    return xr.open_zarr(p, consolidated=False)


def monthly(source: str, include_provisional: bool = True) -> xr.Dataset:
    """Monthly dataset (pr, pr_total, provisional flag) on the IMD grid."""
    ds = open_zarr(MONTHLY_SOURCES[source]["zarr"])[["pr", "pr_total"]]
    ds = ds.assign(provisional=("time", np.zeros(ds.sizes["time"], dtype=bool)))
    if source == "imd" and include_provisional and zarr_path("imd_2026_monthly.zarr").exists():
        p = open_zarr("imd_2026_monthly.zarr")[["pr", "pr_total"]]
        p = p.sel(time=~p.time.isin(ds.time))
        p = p.assign(provisional=("time", np.ones(p.sizes["time"], dtype=bool)))
        ds = xr.concat([ds, p], dim="time")
    return ds


@lru_cache(maxsize=1)
def regions_ds() -> xr.Dataset:
    return open_zarr("regions.zarr").load()


def regions() -> list[dict[str, Any]]:
    meta: list[dict[str, Any]] = json.loads(regions_ds().attrs["regions"])
    return meta


def region(region_id: str) -> dict[str, Any]:
    for r in regions():
        if r["id"] == region_id:
            return r
    raise KeyError(region_id)


def mask(region_id: str) -> xr.DataArray:
    return regions_ds()["mask"].sel(region=region_id).drop_vars("region")


@lru_cache(maxsize=1)
def weights() -> xr.DataArray:
    return xr.DataArray(IMD_025.cell_area_weights(), dims=("lat", "lon"),
                        coords={"lat": IMD_025.lat, "lon": IMD_025.lon})


def land_mask() -> xr.DataArray:
    return mask("india")


def sources_for_region(region_id: str) -> list[str]:
    n = region(region_id)["n_cells"]
    return [s for s, m in MONTHLY_SOURCES.items()
            if (m["cell"] or n >= GPCP_MIN_CELLS) and zarr_path(m["zarr"]).exists()]


@lru_cache(maxsize=1)
def region_monthly() -> xr.Dataset:
    p = derived_dir() / "region_monthly.nc"
    if not p.exists():
        raise SourceUnavailableError("derived", "region_monthly.nc missing (make precompute)")
    return xr.open_dataset(p).load()


def region_series(source: str, region_id: str) -> pd.Series:
    ds = region_monthly()
    s = ds["pr_total"].sel(source=source, region=region_id).to_series().dropna()
    return s


def region_provisional() -> pd.Series:
    ds = region_monthly()
    return ds["provisional"].to_series()


def cell_index(lat: float, lon: float) -> tuple[int, int] | None:
    i = int(round((lat - IMD_025.lat0) / IMD_025.dlat))
    j = int(round((lon - IMD_025.lon0) / IMD_025.dlon))
    if 0 <= i < IMD_025.nlat and 0 <= j < IMD_025.nlon:
        return i, j
    return None
