"""Grid layers for the globe and maps, served as compact binary arrays.

Binary format (little-endian):
  bytes 0-3   b"RGRD"
  4-7         uint32 version (1)
  8-11        uint32 nlat
  12-15       uint32 nlon
  16-31       float32 lat0, lon0, dlat, dlon   (centre of first cell; lat ascending)
  32-39       float32 scale, offset            (value = int16 * scale + offset)
  40-         int16[nlat*nlon] row-major, -32768 = no data
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import store
from rainfall.analysis import climatology, consensus

NODATA = -32768


@dataclass
class Layer:
    values: np.ndarray  # (nlat, nlon), lat ascending
    lat0: float
    lon0: float
    dlat: float
    dlon: float
    meta: dict[str, Any]


def encode(layer: Layer) -> bytes:
    v = layer.values.astype(np.float64)
    finite = np.isfinite(v)
    vmax = float(np.max(np.abs(v[finite]))) if finite.any() else 1.0
    scale = max(vmax / 32000.0, 1e-6)
    q = np.where(finite, np.round(v / scale), NODATA).astype("<i2")
    nlat, nlon = v.shape
    head = struct.pack("<4sIII4f2f", b"RGRD", 1, nlat, nlon, layer.lat0, layer.lon0, layer.dlat,
                       layer.dlon, scale, 0.0)
    return head + q.tobytes()


def decode(buf: bytes) -> np.ndarray:
    magic, _, nlat, nlon, *_, scale, offset = struct.unpack("<4sIII4f2f", buf[:40])
    assert magic == b"RGRD"
    q = np.frombuffer(buf[40:], dtype="<i2").reshape(nlat, nlon)
    return np.where(q == NODATA, np.nan, q * scale + offset)


def _imd_layer(values: np.ndarray, meta: dict[str, Any]) -> Layer:
    return Layer(values, 6.5, 66.5, 0.25, 0.25, meta)


def _season_total(source: str, year: int,
                  season: str) -> tuple[xr.DataArray, climatology.Normal]:
    ds = store.monthly(source)
    tot = climatology.seasonal_totals(ds["pr_total"], season)
    if year not in tot.year.values:
        raise store.SourceUnavailableError(source, f"{season} {year} not available")
    nrm = climatology.normal(tot)
    return tot.sel(year=year), nrm


def season_departure(source: str, year: int, season: str = "JJAS") -> Layer:
    if not store.MONTHLY_SOURCES.get(source, {}).get("cell"):
        raise store.SourceUnavailableError(source, "not available per 0.25° cell")
    t, nrm = _season_total(source, year, season)
    # cells with (almost) no normal season rain give meaningless percentages
    dep = (100 * (t - nrm.mean) / nrm.mean).where(store.land_mask() & (nrm.mean > 1.0)).values
    prov = bool(source == "imd" and year >= 2026)
    return _imd_layer(dep, {"var": "season_departure_pct", "units": "% of normal",
                            "source": source, "season": season, "year": year,
                            "baseline": list(climatology.BASELINE), "provisional": prov,
                            "method": "100 x (season total - 1991–2020 mean) / mean, per cell"})


def month_departure(source: str, month: str) -> Layer:
    ds = store.monthly(source)
    t = pd.Timestamp(month + "-01")
    if t not in pd.DatetimeIndex(ds.time.values):
        raise store.SourceUnavailableError(source, f"{month} not available")
    tot = ds["pr_total"]
    base = tot.sel(time=slice(f"{climatology.BASELINE[0]}", f"{climatology.BASELINE[1]}"))
    clim = base.where(base.time.dt.month == t.month, drop=True).mean("time")
    dep = (100 * (tot.sel(time=t) - clim) / clim).where(store.land_mask())
    dep = dep.where(clim > 5)  # months with < 5 mm normal give meaningless percentages
    return _imd_layer(dep.values, {
        "var": "month_departure_pct", "units": "% of normal", "source": source, "month": month,
        "provisional": bool(ds["provisional"].sel(time=t)),
        "method": "100 x (month total - 1991–2020 mean for that month) / mean; cells with a "
                  "normal below 5 mm are blank"})


def consensus_layer(year: int, season: str = "JJAS") -> Layer:
    zs, ts, used = [], [], []
    for s, m in store.MONTHLY_SOURCES.items():
        if not m["cell"]:
            continue
        try:
            t, nrm = _season_total(s, year, season)
        except store.SourceUnavailableError:
            continue
        zs.append(((t - nrm.mean) / nrm.std).values)
        ts.append(t.values)
        used.append(s)
    if len(used) < 2:
        raise store.SourceUnavailableError("consensus", "fewer than two sources for this period")
    g = consensus.agreement_grid(np.stack(zs), np.stack(ts))
    sc = np.where(store.land_mask().values, g["score"], np.nan)
    return _imd_layer(sc, {"var": "agreement_score", "units": "0–100", "sources": used,
                           "season": season, "year": year, "version": consensus.VERSION})


def derived_map(name: str) -> Layer:
    ds = xr.open_zarr(store.derived_dir() / "maps.zarr", consolidated=False)
    if name not in ds:
        raise store.SourceUnavailableError("maps", f"unknown map {name}")
    meta = {"var": name, "units": {"rx1day_rl100": "mm"}.get(name, "")}
    if name.startswith("jjas_trend") and not name.endswith(("_p", "_fdr")):
        meta.update(units="mm/decade", method="Sen's slope; significance mask in *_fdr")
    if name.startswith("composite") and not name.endswith(("_p", "_fdr")):
        meta.update(units="percentage points", method="phase minus neutral JJAS departure")
    return _imd_layer(ds[name].values, meta)


def gpcp_global_departure(month: str | None = None, year: int | None = None,
                          season: str = "JJAS") -> Layer:
    ds = store.open_zarr("gpcp_global_monthly.zarr")
    pr = ds["pr"] * ds["pr"].time.dt.days_in_month
    base = pr.sel(time=slice(f"{climatology.BASELINE[0]}", f"{climatology.BASELINE[1]}"))
    if month:
        t = pd.Timestamp(month + "-01")
        clim = base.where(base.time.dt.month == t.month, drop=True).mean("time")
        cur = pr.sel(time=t)
        label: dict[str, Any] = {"month": month}
    else:
        months = climatology.SEASONS[season]
        sel = pr.where(pr.time.dt.month.isin(months), drop=True)
        tot = sel.groupby("time.year").sum(min_count=len(months))
        if year not in tot.year.values:
            raise store.SourceUnavailableError("gpcp", f"{season} {year} not available")
        clim = tot.sel(year=slice(*climatology.BASELINE)).mean("year")
        cur = tot.sel(year=year)
        label = {"season": season, "year": year}
    dep = (100 * (cur - clim) / clim).where(clim > 10)
    lat = ds.lat.values
    lon = ds.lon.values
    v = dep.values
    return Layer(v, float(lat[0]), float(lon[0]), float(lat[1] - lat[0]), float(lon[1] - lon[0]),
                 {"var": "departure_pct", "units": "% of normal", "source": "gpcp",
                  "resolution": "2.5°", **label,
                  "method": "100 x (total - 1991–2020 mean) / mean; blank where normal < 10 mm"})


def gpcp_precip(month: str) -> Layer:
    """Absolute GPCP monthly precipitation (mm/day): the globe's 'rain clouds' layer."""
    ds = store.open_zarr("gpcp_global_monthly.zarr")
    t = pd.Timestamp(month + "-01")
    if t not in pd.DatetimeIndex(ds.time.values):
        raise store.SourceUnavailableError("gpcp", f"{month} not available")
    v = ds["pr"].sel(time=t)
    lat, lon = ds.lat.values, ds.lon.values
    return Layer(v.values, float(lat[0]), float(lon[0]), float(lat[1] - lat[0]),
                 float(lon[1] - lon[0]),
                 {"var": "pr", "units": "mm/day", "source": "gpcp", "month": month,
                  "resolution": "2.5°", "method": "GPCP v2.3 monthly mean precipitation rate"})
