"""IMD 0.25° gridded daily rainfall (archive + provisional real-time).

Access verified 2026-12-03 (docs/DATA_SOURCES.md §1):
  archive : POST https://imdpune.gov.in/cmpg/Griddata/rainfall.php        rain=<YYYY>
  realtime: POST https://imdpune.gov.in/cmpg/Realtimedata/Rainfall/rain.php rain=<DDMMYYYY>
Format: little-endian float32, day-major, each day [129 lat][135 lon], latitude
ascending from 6.5°N, longitude from 66.5°E, missing = -999. Units mm/day.
"""

from __future__ import annotations

import calendar
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from rainfall import config, provenance
from rainfall.grids import IMD_025
from rainfall.ingest import http

log = logging.getLogger(__name__)

SOURCE = "imd"
ARCHIVE_URL = "https://imdpune.gov.in/cmpg/Griddata/rainfall.php"
REALTIME_URL = "https://imdpune.gov.in/cmpg/Realtimedata/Rainfall/rain.php"
FIRST_YEAR = 1901
MISSING = -999.0
DAY_BYTES = IMD_025.nlat * IMD_025.nlon * 4


def days_in_year(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


def archive_relpath(year: int) -> str:
    return f"raw/imd/archive/ind{year}_rfp25.grd"


def realtime_relpath(day: date) -> str:
    return f"raw/imd/realtime/{day.year}/{day.isoformat()}.grd"


def _ensure(
    rel: str,
    url: str,
    form: dict[str, str],
    expected: int,
    version: str,
    notes: str,
    data_dir: Path,
    manifest_dir: Path | None,
    force: bool,
) -> provenance.ManifestEntry | None:
    existing = provenance.load(SOURCE, manifest_dir).get(rel)
    if existing and not force and provenance.verify(existing, data_dir):
        return existing
    try:
        d = http.fetch(url, data_dir / rel, method="POST", data=form, expected_bytes=expected)
    except http.EmptyResponseError:
        log.warning("IMD has no data for %s (empty reply)", form)
        return None
    entry = provenance.ManifestEntry(
        source=SOURCE,
        dataset="IMD gridded rainfall 0.25° daily",
        version=version,
        url=url,
        request={"method": "POST", "form": form},
        local_path=rel,
        bytes=d.bytes,
        sha256=d.sha256,
        accessed=provenance.utc_now(),
        remote=d.remote,
        notes=notes,
    )
    provenance.append(entry, manifest_dir)
    return entry


def download_year(
    year: int,
    *,
    data_dir: Path | None = None,
    manifest_dir: Path | None = None,
    force: bool = False,
) -> provenance.ManifestEntry | None:
    if year < FIRST_YEAR:
        raise ValueError(f"IMD archive starts in {FIRST_YEAR}")
    return _ensure(
        archive_relpath(year),
        ARCHIVE_URL,
        {"rain": str(year)},
        days_in_year(year) * DAY_BYTES,
        "archive",
        "",
        data_dir or config.DATA_DIR,
        manifest_dir,
        force,
    )


def download_realtime_day(
    day: date,
    *,
    data_dir: Path | None = None,
    manifest_dir: Path | None = None,
    force: bool = False,
) -> provenance.ManifestEntry | None:
    return _ensure(
        realtime_relpath(day),
        REALTIME_URL,
        {"rain": day.strftime("%d%m%Y")},
        DAY_BYTES,
        "realtime-provisional",
        "PROVISIONAL: IMD real-time analysis, may be revised",
        data_dir or config.DATA_DIR,
        manifest_dir,
        force,
    )


def download_years(years: list[int], workers: int = 3, **kw: object) -> list[int]:
    """Download several archive years in parallel; returns years with data."""
    with ThreadPoolExecutor(workers) as ex:
        results = list(ex.map(lambda y: (y, download_year(y, **kw)), years))  # type: ignore[arg-type]
    return [y for y, e in results if e is not None]


def _decode(raw: np.ndarray, ndays: int) -> np.ndarray:
    arr = raw.reshape(ndays, IMD_025.nlat, IMD_025.nlon).astype(np.float32)
    arr[arr == MISSING] = np.nan
    if np.nanmin(arr) < 0:
        raise ValueError(f"IMD file has negative rainfall other than {MISSING}")
    return arr


def read_year(path: Path, year: int) -> xr.DataArray:
    nd = days_in_year(year)
    raw = np.fromfile(path, dtype="<f4")
    if raw.size != nd * IMD_025.nlat * IMD_025.nlon:
        raise ValueError(f"{path}: {raw.size} values, expected {nd} days of 129x135")
    return _to_dataarray(_decode(raw, nd), pd.date_range(f"{year}-01-01", periods=nd, freq="D"))


def read_realtime_day(path: Path, day: date) -> xr.DataArray:
    raw = np.fromfile(path, dtype="<f4")
    if raw.size != IMD_025.nlat * IMD_025.nlon:
        raise ValueError(f"{path}: not one day of 129x135")
    return _to_dataarray(_decode(raw, 1), pd.DatetimeIndex([pd.Timestamp(day)]))


def _to_dataarray(arr: np.ndarray, times: pd.DatetimeIndex) -> xr.DataArray:
    return xr.DataArray(
        arr,
        dims=("time", "lat", "lon"),
        coords={"time": times, "lat": IMD_025.lat, "lon": IMD_025.lon},
        name="pr",
        attrs={"units": "mm/day", "long_name": "daily rainfall"},
    )


# Points whose land/sea status is unambiguous. Used to catch a flipped or shifted
# grid on real data (a geometry check, not a value check).
GEOMETRY_CHECKS: list[tuple[str, float, float, bool]] = [
    ("Thiruvananthapuram region (land)", 8.5, 77.0, True),
    ("New Delhi (land)", 28.5, 77.25, True),
    ("Leh, Ladakh (land)", 34.25, 77.5, True),
    ("Bay of Bengal (sea)", 15.0, 88.0, False),
    ("Arabian Sea (sea)", 15.0, 66.5, False),
    ("Tibetan Plateau, outside India (no data)", 32.0, 90.0, False),
]


def check_geometry(da: xr.DataArray) -> list[str]:
    """Return failures of the land/sea sanity checks (empty list = pass)."""
    has_data = da.notnull().any("time")
    fails = []
    for label, lat, lon, expect in GEOMETRY_CHECKS:
        got = bool(has_data.sel(lat=lat, lon=lon, method="nearest"))
        if got != expect:
            fails.append(f"{label}: has_data={got}, expected {expect}")
    return fails
