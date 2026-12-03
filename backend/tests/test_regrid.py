"""Known-answer tests for the conservative rectilinear regridder. All inputs are
SYNTHETIC arrays constructed here."""

from __future__ import annotations

import math

import numpy as np
import pytest

from rainfall.grids import IMD_025, GridSpec
from rainfall.harmonise.regrid import (
    ConservativeRegridder,
    edges_from_centres,
    overlap_matrix,
    regrid_dataarray,
)
from rainfall.ingest.chirps import RES, window_for


def rg(
    src_lon: list[float], src_lat: list[float], tgt_lon: list[float], tgt_lat: list[float]
) -> ConservativeRegridder:
    return ConservativeRegridder(
        np.array(src_lon), np.array(src_lat), np.array(tgt_lon), np.array(tgt_lat)
    )


def test_overlap_matrix_by_hand() -> None:
    w = overlap_matrix(np.array([0.0, 1.0, 2.0, 3.0]), np.array([0.5, 2.5]))
    np.testing.assert_allclose(w, [[0.5, 1.0, 0.5]])


def test_edges_from_centres() -> None:
    np.testing.assert_allclose(edges_from_centres([1.0, 2.0, 3.0]), [0.5, 1.5, 2.5, 3.5])
    with pytest.raises(ValueError):
        edges_from_centres([1.0, 2.0, 4.0])
    with pytest.raises(ValueError):
        edges_from_centres([3.0, 2.0, 1.0])


def test_hand_computed_two_by_two_to_one() -> None:
    # Source: lat bands [0,30] and [30,60], lon cells [0,1] and [1,2].
    # Rows are latitude (south first). Values [[1,2],[3,4]].
    r = rg([0, 1, 2], [0, 30, 60], [0, 2], [0, 60])
    v, cov = r.regrid(np.array([[1.0, 2.0], [3.0, 4.0]]))
    a_south = math.sin(math.radians(30)) - 0.0  # 0.5
    a_north = math.sin(math.radians(60)) - a_south  # sqrt(3)/2 - 1/2
    expected = (a_south * (1 + 2) + a_north * (3 + 4)) / (2 * (a_south + a_north))
    assert v[0, 0] == pytest.approx(expected, rel=1e-12)
    assert expected == pytest.approx(2.3452994616, rel=1e-9)
    assert cov[0, 0] == pytest.approx(1.0)


def test_identity_on_same_grid() -> None:
    g = GridSpec("g", 0.125, 10.125, 0.25, 0.25, 8, 6)
    x = np.random.default_rng(0).gamma(2.0, 3.0, size=(3, g.nlat, g.nlon))
    r = ConservativeRegridder.from_coords(g.lon, g.lat, g)
    v, cov = r.regrid(x)
    np.testing.assert_allclose(v, x, rtol=1e-12)
    np.testing.assert_allclose(cov, 1.0)


def test_constant_field_preserved_on_misaligned_grids() -> None:
    # The CHIRPS 0.05° grid is offset from the IMD 0.25° cell edges by half a pixel.
    win = window_for(IMD_025)
    lon = win.west + RES * (np.arange(win.width) + 0.5)
    lat = (win.north - RES * win.height) + RES * (np.arange(win.height) + 0.5)
    r = ConservativeRegridder.from_coords(lon, lat, IMD_025)
    v, cov = r.regrid(np.full((win.height, win.width), 7.25))
    np.testing.assert_allclose(v, 7.25, rtol=1e-12)
    np.testing.assert_allclose(cov, 1.0, rtol=1e-12)  # window covers every IMD cell


def test_area_integral_conserved() -> None:
    # Same outer domain, incommensurate resolutions (0.1° -> 1/3°).
    src_lon = np.linspace(0, 1, 11)
    src_lat = np.linspace(20, 21, 11)
    tgt_lon = np.linspace(0, 1, 4)
    tgt_lat = np.linspace(20, 21, 4)
    r = ConservativeRegridder(src_lon, src_lat, tgt_lon, tgt_lat)
    x = np.random.default_rng(1).uniform(0, 50, size=(10, 10))
    v, _ = r.regrid(x, min_coverage=0.0)
    src_area = np.outer(np.diff(np.sin(np.deg2rad(src_lat))), np.diff(src_lon))
    assert (v * r.tgt_area).sum() == pytest.approx((x * src_area).sum(), rel=1e-12)


def test_linear_field_aligned_aggregation_is_exact_mean() -> None:
    # Aggregating 4x in longitude: f(lon) = lon, cell means = centres.
    src_lon = np.arange(0, 2.01, 0.25)
    tgt_lon = np.arange(0, 2.01, 1.0)
    r = ConservativeRegridder(src_lon, np.array([0.0, 1.0]), tgt_lon, np.array([0.0, 1.0]))
    centres = (src_lon[:-1] + src_lon[1:]) / 2
    v, _ = r.regrid(centres[None, :])
    np.testing.assert_allclose(v[0], [0.5, 1.5])


def test_nan_renormalisation_and_coverage() -> None:
    # Four equal-area cells (symmetric about the equator), one missing.
    r = rg([0, 1, 2], [-10, 0, 10], [0, 2], [-10, 10])
    x = np.array([[1.0, np.nan], [3.0, 5.0]])
    v, cov = r.regrid(x, min_coverage=0.5)
    assert v[0, 0] == pytest.approx(3.0)
    assert cov[0, 0] == pytest.approx(0.75)
    v2, _ = r.regrid(x, min_coverage=0.8)
    assert np.isnan(v2[0, 0])


def test_all_nan_target_is_nan() -> None:
    r = rg([0, 1, 2], [0, 1], [0, 2], [0, 1])
    v, cov = r.regrid(np.array([[np.nan, np.nan]]))
    assert np.isnan(v[0, 0]) and cov[0, 0] == 0.0


def test_leading_dims_and_dataarray_wrapper() -> None:
    import xarray as xr

    g = GridSpec("t", 0.5, 0.5, 1.0, 1.0, 2, 2)
    src = xr.DataArray(
        np.arange(2 * 4 * 4, dtype=float).reshape(2, 4, 4),
        dims=("time", "lat", "lon"),
        coords={"time": [0, 1], "lat": [0.25, 0.75, 1.25, 1.75], "lon": [0.25, 0.75, 1.25, 1.75]},
        name="pr",
    )
    out, cov = regrid_dataarray(src, g)
    assert out.dims == ("time", "lat", "lon") and out.shape == (2, 2, 2)
    np.testing.assert_allclose(cov.values, 1.0)
    # Means of each 2x2 block are close to (not exactly, sin-lat weights) the plain mean.
    plain = src.values.reshape(2, 2, 2, 2, 2).mean(axis=(2, 4))
    np.testing.assert_allclose(out.values, plain, rtol=2e-3)
