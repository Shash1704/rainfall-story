"""First-order conservative regridding between regular lat-lon grids.

For rectilinear grids, the area of overlap between a source cell and a target
cell factorises into (longitude overlap) x (overlap in sin(latitude)), because
the area of a lat-lon cell on the sphere is R^2 * dlon * (sin(lat_n) - sin(lat_s)).
The remapped value is the area-weighted mean of the source cells that overlap
the target cell:

    v_t = sum_s A_ts x_s / sum_s A_ts      (over valid, i.e. non-NaN, sources)

with A_ts = Wlat[t_i, s_a] * Wlon[t_j, s_b]. This is exactly the first-order
conservative scheme (as in ESMF/xESMF "conservative_normed") restricted to
rectilinear grids. ``coverage`` is the fraction of each target cell covered by
valid source cells; targets with coverage below ``min_coverage`` become NaN.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import xarray as xr

from rainfall.grids import GridSpec

F64 = npt.NDArray[np.float64]


def overlap_matrix(src_edges: F64, tgt_edges: F64) -> F64:
    """(n_tgt, n_src) lengths of overlap between 1-D cells given by ascending edges."""
    s_lo, s_hi = src_edges[:-1][None, :], src_edges[1:][None, :]
    t_lo, t_hi = tgt_edges[:-1][:, None], tgt_edges[1:][:, None]
    out: F64 = np.clip(np.minimum(s_hi, t_hi) - np.maximum(s_lo, t_lo), 0.0, None)
    return out


def edges_from_centres(c: npt.ArrayLike, rtol: float = 1e-6) -> F64:
    """Edges of a regular 1-D axis given ascending cell centres."""
    c = np.asarray(c, dtype=np.float64)
    if c.size < 2:
        raise ValueError("need at least two cell centres")
    d = np.diff(c)
    if np.any(d <= 0):
        raise ValueError("centres must be strictly ascending")
    if not np.allclose(d, d[0], rtol=rtol, atol=1e-9):
        raise ValueError("axis is not regular")
    step = float(np.mean(d))
    return np.concatenate([[c[0] - step / 2], c + step / 2])


@dataclass
class ConservativeRegridder:
    src_lon_edges: F64
    src_lat_edges: F64
    tgt_lon_edges: F64
    tgt_lat_edges: F64

    def __post_init__(self) -> None:
        self.w_lon = overlap_matrix(self.src_lon_edges, self.tgt_lon_edges)
        sin_s = np.sin(np.deg2rad(self.src_lat_edges))
        sin_t = np.sin(np.deg2rad(self.tgt_lat_edges))
        self.w_lat = overlap_matrix(sin_s, sin_t)
        self.tgt_area = np.outer(np.diff(sin_t), np.diff(self.tgt_lon_edges))

    @classmethod
    def from_coords(
        cls, src_lon: npt.ArrayLike, src_lat: npt.ArrayLike, target: GridSpec
    ) -> ConservativeRegridder:
        return cls(
            edges_from_centres(src_lon),
            edges_from_centres(src_lat),
            target.lon_edges.astype(np.float64),
            target.lat_edges.astype(np.float64),
        )

    def regrid(self, values: npt.ArrayLike, min_coverage: float = 0.5) -> tuple[F64, F64]:
        """Regrid an array shaped (..., n_src_lat, n_src_lon).

        Returns (values, coverage), shaped (..., n_tgt_lat, n_tgt_lon).
        """
        x = np.asarray(values, dtype=np.float64)
        valid = np.isfinite(x)
        x0 = np.where(valid, x, 0.0)
        num = self.w_lat @ x0 @ self.w_lon.T
        den = self.w_lat @ valid.astype(np.float64) @ self.w_lon.T
        with np.errstate(invalid="ignore", divide="ignore"):
            out = num / den
            coverage = den / self.tgt_area
        out[(den <= 0) | (coverage < min_coverage - 1e-12)] = np.nan
        return out, coverage


def regrid_dataarray(
    da: xr.DataArray, target: GridSpec, min_coverage: float = 0.5
) -> tuple[xr.DataArray, xr.DataArray]:
    """Regrid a (..., lat, lon) DataArray with ascending coords onto ``target``."""
    da = da.transpose(..., "lat", "lon")
    rg = ConservativeRegridder.from_coords(da["lon"].values, da["lat"].values, target)
    vals, cov = rg.regrid(da.values, min_coverage)
    lead = {d: da[d] for d in da.dims[:-2]}
    coords = {**lead, "lat": target.lat, "lon": target.lon}
    out = xr.DataArray(
        vals.astype(np.float32),
        dims=da.dims,
        coords=coords,
        name=da.name,
        attrs={
            **da.attrs,
            "regridding": f"first-order conservative to {target.name}, min_coverage={min_coverage}",
        },
    )
    cov_da = xr.DataArray(
        cov.astype(np.float32),
        dims=da.dims,
        coords=coords,
        name="coverage",
        attrs={"long_name": "fraction of target cell covered by valid source"},
    )
    return out, cov_da
