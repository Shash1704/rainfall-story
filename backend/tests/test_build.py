"""End-to-end harmonisation on SYNTHETIC raw files written to a temp data dir."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio
import xarray as xr
from rasterio.transform import from_origin

from rainfall import provenance
from rainfall.grids import IMD_025
from rainfall.harmonise import build
from rainfall.ingest import chirps, imd


def _register(source: str, rel: str, data_dir: Path) -> None:
    p = data_dir / rel
    provenance.append(
        provenance.ManifestEntry(
            source=source,
            dataset="SYNTHETIC",
            version="test",
            url="synthetic://",
            local_path=rel,
            bytes=p.stat().st_size,
            sha256=provenance.sha256_file(p),
            accessed=provenance.utc_now(),
        )
    )


def _india_like_mask() -> np.ndarray:
    has = np.ones((IMD_025.nlat, IMD_025.nlon), dtype=bool)
    for _, lat, lon, expect in imd.GEOMETRY_CHECKS:
        has[round((lat - 6.5) / 0.25), round((lon - 66.5) / 0.25)] = expect
    return has


def test_imd_daily_and_monthly(tmp_data: Path) -> None:
    mask = _india_like_mask()
    for year in (2023, 2024):
        nd = imd.days_in_year(year)
        arr = np.where(mask, 2.0, imd.MISSING)[None].repeat(nd, 0).astype("<f4")
        if year == 2024:
            arr[31 + 4, 100, 50] = imd.MISSING  # 5 Feb 2024 missing at one cell
        rel = imd.archive_relpath(year)
        (tmp_data / rel).parent.mkdir(parents=True, exist_ok=True)
        arr.tofile(tmp_data / rel)
        _register(imd.SOURCE, rel, tmp_data)

    daily = build.build_imd_daily([2023, 2024])
    d = xr.open_zarr(daily, consolidated=False)
    assert d.sizes["time"] == 365 + 366
    assert d.attrs["source_id"] == "imd" and len(d.attrs["raw_manifest_digest"]) == 64

    m = xr.open_zarr(build.build_imd_monthly(daily), consolidated=False)
    assert m.sizes["time"] == 24
    feb = m.sel(time="2024-02-01")
    assert float(feb["pr_total"].isel(lat=0, lon=0)) == pytest.approx(2.0 * 29)
    assert float(feb["pr"].isel(lat=0, lon=0)) == pytest.approx(2.0)
    assert int(feb["n_valid_days"].isel(lat=100, lon=50)) == 28
    assert np.isnan(float(feb["pr"].isel(lat=100, lon=50)))  # incomplete month -> NaN
    assert np.isnan(float(feb["pr_total"].isel(lat=100, lon=50)))


def test_imd_build_refuses_tampered_raw(tmp_data: Path) -> None:
    rel = imd.archive_relpath(2023)
    (tmp_data / rel).parent.mkdir(parents=True, exist_ok=True)
    np.zeros(365 * 129 * 135, dtype="<f4").tofile(tmp_data / rel)
    _register(imd.SOURCE, rel, tmp_data)
    (tmp_data / rel).write_bytes(b"tampered")
    with pytest.raises(FileNotFoundError, match="checksum"):
        build.build_imd_daily([2023])


def test_chirps_monthly_units_and_regrid(tmp_data: Path) -> None:
    win = chirps.window_for(IMD_025)
    arr = np.full((win.height, win.width), 62.0, dtype=np.float32)  # 62 mm in the month
    arr[:, : win.width // 2] = chirps.OCEAN  # west half ocean
    for y, mth in [(2024, 1), (2024, 2)]:
        rel = chirps.relpath(y, mth, "india")
        p = tmp_data / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        prof = {
            "driver": "GTiff",
            "dtype": "float32",
            "width": win.width,
            "height": win.height,
            "count": 1,
            "crs": "EPSG:4326",
            "transform": from_origin(win.west, win.north, 0.05, 0.05),
        }
        with rasterio.open(p, "w", **prof) as ds:
            ds.write(arr, 1)
        _register(chirps.SOURCE, rel, tmp_data)

    ds = xr.open_zarr(build.build_chirps_monthly([(2024, 1), (2024, 2)]), consolidated=False)
    east = ds.sel(lon=95.0, lat=20.0)
    assert float(east["pr_total"].sel(time="2024-01-01")) == pytest.approx(62.0)
    assert float(east["pr"].sel(time="2024-01-01")) == pytest.approx(62.0 / 31)
    assert float(east["pr"].sel(time="2024-02-01")) == pytest.approx(62.0 / 29)
    assert float(east["coverage"].sel(time="2024-01-01")) == pytest.approx(1.0)
    assert np.isnan(float(ds["pr"].sel(lon=70.0, lat=20.0, time="2024-01-01")))
    assert "conservative" in ds.attrs["regridding"]
