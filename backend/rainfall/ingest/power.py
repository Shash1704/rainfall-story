"""MERRA-2 precipitation (PRECTOTCORR) via the NASA POWER API — keyless.

Verified 2026-12-03 (docs/DATA_SOURCES.md §5):
  GET https://power.larc.nasa.gov/api/temporal/monthly/regional?parameters=PRECTOTCORR
      &community=AG&latitude-min=&latitude-max=&longitude-min=&longitude-max=
      &start=YYYY&end=YYYY&format=JSON
Regional requests are limited to 10° of latitude and longitude. Points sit on
the MERRA-2 grid (0.5° lat x 0.625° lon cell centres). Units mm/day (monthly
mean); keys YYYYMM with month 13 = annual. Fill -999. As of 2026-12-03 the
2026 values are all fill (not yet available).

Point daily series for the location view use the daily point endpoint.
"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config, provenance
from rainfall.ingest import http

log = logging.getLogger(__name__)

SOURCE = "merra2_power"
BASE = "https://power.larc.nasa.gov/api/temporal/monthly/regional"
POINT_DAILY = "https://power.larc.nasa.gov/api/temporal/daily/point"
FILL = -999.0
DLAT, DLON = 0.5, 0.625


def tiles(bounds: tuple[float, float, float, float], step: float = 10.0
          ) -> list[tuple[float, float, float, float]]:
    """Split (west, south, east, north) into <= step-degree request boxes."""
    w, s, e, n = bounds
    out = []
    la = s
    while la < n - 1e-9:
        lo = w
        la2 = min(la + step, n)
        while lo < e - 1e-9:
            lo2 = min(lo + step, e)
            out.append((lo, la, lo2, la2))
            lo = lo2
        la = la2
    return out


def tile_url(t: tuple[float, float, float, float], start: int, end: int) -> str:
    w, s, e, n = t
    return (f"{BASE}?parameters=PRECTOTCORR&community=AG&latitude-min={s}&latitude-max={n}"
            f"&longitude-min={w}&longitude-max={e}&start={start}&end={end}&format=JSON")


def fetch_region(bounds: tuple[float, float, float, float], start: int, end: int,
                 region: str = "india", force: bool = False) -> list[provenance.ManifestEntry]:
    entries = []
    for t in tiles(bounds):
        rel = f"raw/merra2_power/{region}/monthly_{start}_{end}_{t[0]}_{t[1]}_{t[2]}_{t[3]}.json"
        url = tile_url(t, start, end)
        existing = provenance.load(SOURCE).get(rel)
        if existing and not force and provenance.verify(existing, config.DATA_DIR):
            entries.append(existing)
            continue
        d = http.fetch(url, config.DATA_DIR / rel, timeout=300)
        e = provenance.ManifestEntry(
            source=SOURCE, dataset="MERRA-2 PRECTOTCORR via NASA POWER (monthly, regional)",
            version="POWER API v2.10.x / MERRA-2", url=url, request={"method": "GET"},
            local_path=rel, bytes=d.bytes, sha256=d.sha256, accessed=provenance.utc_now(),
            remote=d.remote)
        provenance.append(e)
        entries.append(e)
        log.info("POWER tile %s ok", t)
    return entries


def read_tiles(paths: list[Path]) -> xr.DataArray:
    """Merge tile JSONs into a (time, lat, lon) DataArray of monthly mean mm/day."""
    recs: dict[tuple[float, float], dict[str, float]] = {}
    for p in paths:
        d = json.loads(p.read_text())
        for f in d["features"]:
            lon, lat = f["geometry"]["coordinates"][:2]
            recs[(round(lat, 4), round(lon, 4))] = f["properties"]["parameter"]["PRECTOTCORR"]
    lats = np.array(sorted({k[0] for k in recs}))
    lons = np.array(sorted({k[1] for k in recs}))
    keys = sorted({k for v in recs.values() for k in v if not k.endswith("13")})
    times = pd.DatetimeIndex([pd.Timestamp(year=int(k[:4]), month=int(k[4:]), day=1)
                              for k in keys])
    arr = np.full((len(keys), lats.size, lons.size), np.nan, dtype=np.float32)
    li = {v: i for i, v in enumerate(lats)}
    lj = {v: j for j, v in enumerate(lons)}
    for (la, lo), series in recs.items():
        for t, k in enumerate(keys):
            v = series.get(k, FILL)
            if v is not None and v > FILL + 1:
                arr[t, li[la], lj[lo]] = v
    for axis, step in ((lats, DLAT), (lons, DLON)):
        if not np.allclose(np.diff(axis), step, atol=1e-3):
            raise ValueError("POWER points are not on the regular MERRA-2 grid")
    return xr.DataArray(arr, dims=("time", "lat", "lon"),
                        coords={"time": times, "lat": lats, "lon": lons}, name="pr",
                        attrs={"units": "mm/day"})


def point_daily_url(lat: float, lon: float, start: str, end: str) -> str:
    return (f"{POINT_DAILY}?parameters=PRECTOTCORR&community=AG&longitude={lon:.4f}"
            f"&latitude={lat:.4f}&start={start}&end={end}&format=JSON")


def parse_point_daily(payload: dict[str, object]) -> pd.Series:
    props = payload["properties"]
    assert isinstance(props, dict)
    vals = props["parameter"]["PRECTOTCORR"]
    s = pd.Series({pd.Timestamp(k): (np.nan if v <= FILL + 1 else v) for k, v in vals.items()},
                  dtype=float)
    return s.sort_index()


def merra2_cell_bounds(lat: float, lon: float) -> tuple[float, float]:
    """Nearest MERRA-2 cell centre."""
    return (round(lat / DLAT) * DLAT, round(lon / DLON) * DLON if math.isfinite(lon) else lon)
