"""IMD binary decoding and geometry. Files are SYNTHETIC, generated in tmp dirs."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest
import xarray as xr

from rainfall.grids import IMD_025
from rainfall.ingest import imd

NLAT, NLON = IMD_025.nlat, IMD_025.nlon


def synthetic_year(year: int) -> np.ndarray:
    """SYNTHETIC: value = day + ilat/1000 + ilon/1e6 encodes position uniquely."""
    nd = imd.days_in_year(year)
    d = np.arange(nd)[:, None, None].astype(np.float64)
    i = np.arange(NLAT)[None, :, None] / 1000
    j = np.arange(NLON)[None, None, :] / 1e6
    return (d + i + j).astype("<f4")


def test_days_in_year() -> None:
    assert imd.days_in_year(2024) == 366
    assert imd.days_in_year(1900 + 100) == 366
    assert imd.days_in_year(2025) == 365
    assert imd.DAY_BYTES == 129 * 135 * 4


def test_read_year_orientation_and_missing(tmp_path: Path) -> None:
    arr = synthetic_year(2024)
    arr[10, 0, 0] = imd.MISSING
    p = tmp_path / "ind2024_rfp25.grd"
    arr.tofile(p)
    da = imd.read_year(p, 2024)
    assert da.sizes == {"time": 366, "lat": 129, "lon": 135}
    assert float(da.lat[0]) == 6.5 and float(da.lat[-1]) == 38.5
    assert float(da.lon[0]) == 66.5 and float(da.lon[-1]) == 100.0
    assert str(da.time.values[-1])[:10] == "2024-12-31"
    # first stored row is the southernmost latitude
    v = float(da.sel(time="2024-01-05", lat=6.75, lon=67.0))
    assert v == pytest.approx(4 + 1 / 1000 + 2 / 1e6, abs=1e-5)
    assert np.isnan(da.isel(time=10, lat=0, lon=0))
    assert da.attrs["units"] == "mm/day"


def test_read_year_rejects_wrong_size(tmp_path: Path) -> None:
    p = tmp_path / "bad.grd"
    synthetic_year(2025).tofile(p)
    with pytest.raises(ValueError, match="expected 366"):
        imd.read_year(p, 2024)


def test_read_year_rejects_negative(tmp_path: Path) -> None:
    arr = synthetic_year(2025)
    arr[0, 5, 5] = -3.0
    p = tmp_path / "neg.grd"
    arr.tofile(p)
    with pytest.raises(ValueError, match="negative"):
        imd.read_year(p, 2025)


def test_read_realtime_day(tmp_path: Path) -> None:
    p = tmp_path / "rt.grd"
    synthetic_year(2025)[:1].tofile(p)
    da = imd.read_realtime_day(p, date(2026, 7, 15))
    assert da.sizes["time"] == 1 and str(da.time.values[0])[:10] == "2026-07-15"


def _mask_like_india(flip: bool) -> xr.DataArray:
    has = np.ones((NLAT, NLON), dtype=bool)
    for _, lat, lon, expect in imd.GEOMETRY_CHECKS:
        i, j = round((lat - 6.5) / 0.25), round((lon - 66.5) / 0.25)
        has[i, j] = expect
    if flip:
        has = has[::-1]
    data = np.where(has, 1.0, np.nan)[None]
    return xr.DataArray(
        data,
        dims=("time", "lat", "lon"),
        coords={"time": [0], "lat": IMD_025.lat, "lon": IMD_025.lon},
    )


def test_geometry_check_detects_flip() -> None:
    assert imd.check_geometry(_mask_like_india(flip=False)) == []
    assert imd.check_geometry(_mask_like_india(flip=True))
