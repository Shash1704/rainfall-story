"""CHIRPS v3.0 final monthly precipitation, India window via HTTP range reads.

Access verified 2026-12-03 (docs/DATA_SOURCES.md §2):
  https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/global/cogs/chirps-v3.0.YYYY.MM.cog
Cloud-optimised GeoTIFF, float32, EPSG:4326, 7200 x 2400 px at 0.05°, top-left
(-180, 60). Ocean is -9999 although no nodata value is declared. Units: mm/month.

Rather than download 30 MB global files, we read only the pixel window covering
the target grid and store it as a local GeoTIFF. Provenance records the remote
object identity (ETag, Last-Modified, Content-Length), the pixel window, and the
SHA-256 of the stored subset.
"""

from __future__ import annotations

import logging
import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import xarray as xr
from rasterio.transform import from_origin
from rasterio.windows import Window

from rainfall import config, provenance
from rainfall.grids import CHIRPS_005_GLOBAL, IMD_025, GridSpec
from rainfall.ingest import http

log = logging.getLogger(__name__)

SOURCE = "chirps_v3"
COG_BASE = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/global/cogs/"
NAME_RE = re.compile(r"^chirps-v3\.0\.(\d{4})\.(\d{2})\.cog$")
OCEAN = -9999.0
RES = 0.05
WEST, NORTH = -180.0, 60.0
GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".cog",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "2",
    "GDAL_HTTP_USERAGENT": config.USER_AGENT,
}


@dataclass(frozen=True)
class PixelWindow:
    col_off: int
    row_off: int
    width: int
    height: int

    @property
    def west(self) -> float:
        return WEST + self.col_off * RES

    @property
    def north(self) -> float:
        return NORTH - self.row_off * RES


def window_for(target: GridSpec, pad_px: int = 0) -> PixelWindow:
    """Smallest whole-pixel window of the CHIRPS grid covering ``target``'s cells."""
    w, s, e, n = target.bounds
    eps = 1e-9
    c0 = math.floor((w - WEST) / RES + eps) - pad_px
    c1 = math.ceil((e - WEST) / RES - eps) + pad_px
    r0 = math.floor((NORTH - n) / RES + eps) - pad_px
    r1 = math.ceil((NORTH - s) / RES - eps) + pad_px
    c0, r0 = max(c0, 0), max(r0, 0)
    c1, r1 = min(c1, CHIRPS_005_GLOBAL.nlon), min(r1, CHIRPS_005_GLOBAL.nlat)
    return PixelWindow(c0, r0, c1 - c0, r1 - r0)


def available_months() -> list[tuple[int, int]]:
    names = http.list_directory(COG_BASE)
    out = []
    for n in names:
        m = NAME_RE.match(n)
        if m:
            out.append((int(m.group(1)), int(m.group(2))))
    return sorted(out)


def cog_url(year: int, month: int) -> str:
    return f"{COG_BASE}chirps-v3.0.{year}.{month:02d}.cog"


def relpath(year: int, month: int, region: str) -> str:
    return f"raw/chirps_v3/monthly/{region}/chirps-v3.0.{year}.{month:02d}.{region}.tif"


def fetch_month(
    year: int,
    month: int,
    *,
    target: GridSpec = IMD_025,
    region: str = "india",
    data_dir: Path | None = None,
    manifest_dir: Path | None = None,
    force: bool = False,
) -> provenance.ManifestEntry:
    data_dir = data_dir or config.DATA_DIR
    rel = relpath(year, month, region)
    url = cog_url(year, month)
    remote = http.head(url)
    existing = provenance.load(SOURCE, manifest_dir).get(rel)
    if (
        existing
        and not force
        and provenance.verify(existing, data_dir)
        and existing.remote.get("ETag") == remote.get("ETag")
        and existing.remote.get("Last-Modified") == remote.get("Last-Modified")
    ):
        return existing

    win = window_for(target)
    with rasterio.Env(**GDAL_ENV), rasterio.open("/vsicurl/" + url) as ds:
        if ds.width != CHIRPS_005_GLOBAL.nlon or ds.height != CHIRPS_005_GLOBAL.nlat:
            raise ValueError(f"{url}: unexpected size {ds.width}x{ds.height}")
        if abs(ds.transform.c - WEST) > 1e-6 or abs(ds.transform.f - NORTH) > 1e-6:
            raise ValueError(f"{url}: unexpected origin {ds.transform}")
        arr = ds.read(1, window=Window(win.col_off, win.row_off, win.width, win.height))
    if arr.shape != (win.height, win.width):
        raise ValueError(f"{url}: short read {arr.shape}")

    dest = data_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tif.part")
    profile = {
        "driver": "GTiff",
        "dtype": "float32",
        "width": win.width,
        "height": win.height,
        "count": 1,
        "crs": "EPSG:4326",
        "transform": from_origin(win.west, win.north, RES, RES),
        "compress": "deflate",
        "predictor": 3,
        "nodata": OCEAN,
    }
    with rasterio.open(tmp, "w", **profile) as out:
        out.write(arr.astype(np.float32), 1)
        out.update_tags(source_url=url, units="mm/month", source_etag=remote.get("ETag", ""))
    tmp.replace(dest)

    entry = provenance.ManifestEntry(
        source=SOURCE,
        dataset="CHIRPS v3.0 monthly (final)",
        version="3.0",
        url=url,
        request={
            "method": "GET range (GDAL /vsicurl)",
            "window_px": win.__dict__,
            "window_bounds": [
                win.west,
                win.north - win.height * RES,
                win.west + win.width * RES,
                win.north,
            ],
            "target_grid": target.name,
        },
        local_path=rel,
        bytes=dest.stat().st_size,
        sha256=provenance.sha256_file(dest),
        accessed=provenance.utc_now(),
        remote=remote,
        notes="Pixel-window subset of the remote COG; values unchanged (float32 mm/month).",
    )
    provenance.append(entry, manifest_dir)
    return entry


def fetch_months(
    months: list[tuple[int, int]], workers: int = 2, **kw: object
) -> tuple[list[provenance.ManifestEntry], dict[tuple[int, int], str]]:
    """Fetch many months; one failure does not stop the rest.

    Returns (entries, failures). CHC rate-limits aggressive clients (HTTP 429
    seen with 4 workers on 2026-12-03), so the default is 2 workers.
    """
    failures: dict[tuple[int, int], str] = {}

    def one(ym: tuple[int, int]) -> provenance.ManifestEntry | None:
        try:
            return fetch_month(ym[0], ym[1], **kw)  # type: ignore[arg-type]
        except Exception as e:  # noqa: BLE001 - reported to caller, batch continues
            log.error("CHIRPS %d-%02d failed: %s", ym[0], ym[1], e)
            failures[ym] = str(e)
            return None

    with ThreadPoolExecutor(workers) as ex:
        got = [e for e in ex.map(one, months) if e is not None]
    return got, failures


def read_month(path: Path, year: int, month: int) -> xr.DataArray:
    """Stored subset -> DataArray (lat ascending), mm/month, ocean = NaN."""
    with rasterio.open(path) as ds:
        arr = ds.read(1).astype(np.float32)
        t = ds.transform
        lon = np.round(t.c + RES * (np.arange(ds.width) + 0.5), 6)
        lat = np.round(t.f - RES * (np.arange(ds.height) + 0.5), 6)
    arr[arr == OCEAN] = np.nan
    if np.nanmin(arr) < 0:
        raise ValueError(f"{path}: negative precipitation other than {OCEAN}")
    da = xr.DataArray(
        arr[None, ::-1, :],
        dims=("time", "lat", "lon"),
        coords={
            "time": [pd.Timestamp(year=year, month=month, day=1)],
            "lat": lat[::-1],
            "lon": lon,
        },
        name="pr",
        attrs={"units": "mm/month"},
    )
    return da
