"""CHIRPS window arithmetic and subset decoding. Rasters are SYNTHETIC."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from rainfall.grids import IMD_025
from rainfall.ingest import chirps


def test_window_for_imd_grid() -> None:
    w = chirps.window_for(IMD_025)
    # IMD outer edges: 66.375..100.125 E, 6.375..38.625 N
    # col = (66.375 + 180) / 0.05 = 4927.5 -> floor 4927; (100.125+180)/0.05 = 5602.5 -> 5603
    # row = (60 - 38.625) / 0.05 = 427.5 -> 427;      (60 - 6.375)/0.05 = 1072.5 -> 1073
    assert w == chirps.PixelWindow(col_off=4927, row_off=427, width=676, height=646)
    assert w.west == pytest.approx(66.35)
    assert w.north == pytest.approx(38.65)
    west, south, east, north = IMD_025.bounds
    assert w.west <= west and w.west + w.width * chirps.RES >= east
    assert w.north >= north and w.north - w.height * chirps.RES <= south


def test_month_name_pattern() -> None:
    m = chirps.NAME_RE.match("chirps-v3.0.2026.10.cog")
    assert m and m.groups() == ("2026", "10")
    assert chirps.NAME_RE.match("chirps-v3.0.monthly.nc") is None


def _write_tif(path: Path, arr: np.ndarray, west: float, north: float) -> None:
    prof = {
        "driver": "GTiff",
        "dtype": "float32",
        "width": arr.shape[1],
        "height": arr.shape[0],
        "count": 1,
        "crs": "EPSG:4326",
        "transform": from_origin(west, north, 0.05, 0.05),
    }
    with rasterio.open(path, "w", **prof) as ds:
        ds.write(arr.astype(np.float32), 1)


def test_read_month_flips_to_ascending_lat_and_masks_ocean(tmp_path: Path) -> None:
    # SYNTHETIC 3x2 raster; top row (north) = [10, -9999], bottom row = [30, 40]
    arr = np.array([[10.0, -9999.0], [20.0, 25.0], [30.0, 40.0]])
    p = tmp_path / "s.tif"
    _write_tif(p, arr, west=70.0, north=20.15)
    da = chirps.read_month(p, 2024, 7)
    np.testing.assert_allclose(da.lat.values, [20.025, 20.075, 20.125])
    np.testing.assert_allclose(da.lon.values, [70.025, 70.075])
    assert float(da.isel(time=0, lat=0, lon=0)) == 30.0  # south-west
    assert np.isnan(da.isel(time=0, lat=2, lon=1))  # north-east ocean
    assert da.attrs["units"] == "mm/month"


def test_read_month_rejects_negative(tmp_path: Path) -> None:
    p = tmp_path / "n.tif"
    _write_tif(p, np.array([[1.0, -2.0]]), west=70.0, north=20.05)
    with pytest.raises(ValueError, match="negative"):
        chirps.read_month(p, 2024, 1)
