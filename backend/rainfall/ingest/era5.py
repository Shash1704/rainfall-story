"""ERA5 monthly-mean total precipitation via the Copernicus CDS (needs a key).

Catalogue verified 2026-12-03: collection ``reanalysis-era5-single-levels-monthly-means``
(DOI 10.24381/cds.f17050d7, CC-BY), 1940-01 to 2026-10. Requires CDSAPI_URL and
CDSAPI_KEY in .env and acceptance of the ERA5 licence on the CDS website.

Units: for monthly means of daily means ("monthly_averaged_reanalysis"),
total_precipitation is in metres of water per day (ECMWF ERA5 documentation:
"monthly means of accumulated variables are expressed per day"). We convert
m/day -> mm/day (x1000). Confirm against CDS docs before first use
(DATA_SOURCES §3 "To confirm").
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import xarray as xr

from rainfall import config, provenance

log = logging.getLogger(__name__)

SOURCE = "era5"
DATASET = "reanalysis-era5-single-levels-monthly-means"


class MissingCredentialsError(RuntimeError):
    pass


def available() -> bool:
    return bool(os.environ.get("CDSAPI_KEY"))


def request_body(years: list[int], area: tuple[float, float, float, float]) -> dict[str, object]:
    """``area`` as CDS expects: (north, west, south, east)."""
    return {
        "product_type": ["monthly_averaged_reanalysis"],
        "variable": ["total_precipitation"],
        "year": [str(y) for y in years],
        "month": [f"{m:02d}" for m in range(1, 13)],
        "time": ["00:00"],
        "area": list(area),
        "data_format": "netcdf",
        "download_format": "unarchived",
    }


def fetch(years: list[int], area: tuple[float, float, float, float], rel: str) -> Path:
    if not available():
        raise MissingCredentialsError("CDSAPI_KEY not set: ERA5 is skipped (see .env.example)")
    import cdsapi  # imported lazily: optional dependency

    dest = config.DATA_DIR / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    c = cdsapi.Client(url=os.environ.get("CDSAPI_URL", "https://cds.climate.copernicus.eu/api"),
                      key=os.environ["CDSAPI_KEY"])
    body = request_body(years, area)
    c.retrieve(DATASET, body, str(dest))
    provenance.append(provenance.ManifestEntry(
        source=SOURCE, dataset=DATASET, version="ERA5", url=f"cds://{DATASET}",
        request=body, local_path=rel, bytes=dest.stat().st_size,
        sha256=provenance.sha256_file(dest), accessed=provenance.utc_now()))
    return dest


def to_mm_per_day(ds: xr.Dataset) -> xr.DataArray:
    tp = ds["tp"]
    units = str(tp.attrs.get("units", "m"))
    if units not in ("m", "m of water equivalent"):
        raise ValueError(f"unexpected ERA5 tp units {units!r}")
    out = (tp * 1000.0).rename("pr")
    out.attrs = {"units": "mm/day"}
    t = "valid_time" if "valid_time" in out.dims else "time"
    out = out.rename({t: "time", "latitude": "lat", "longitude": "lon"}).sortby("lat")
    return out
