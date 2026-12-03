"""Regular latitude-longitude grids, described by cell centres and spacing."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]


@dataclass(frozen=True)
class GridSpec:
    """A regular lat-lon grid. ``lon0``/``lat0`` are the centres of the first
    (westernmost / southernmost) cell; latitude always ascends."""

    name: str
    lon0: float
    lat0: float
    dlon: float
    dlat: float
    nlon: int
    nlat: int

    @property
    def lon(self) -> FloatArray:
        return np.round(self.lon0 + self.dlon * np.arange(self.nlon), 6)

    @property
    def lat(self) -> FloatArray:
        return np.round(self.lat0 + self.dlat * np.arange(self.nlat), 6)

    @property
    def lon_edges(self) -> FloatArray:
        return np.round(self.lon0 - self.dlon / 2 + self.dlon * np.arange(self.nlon + 1), 6)

    @property
    def lat_edges(self) -> FloatArray:
        return np.round(self.lat0 - self.dlat / 2 + self.dlat * np.arange(self.nlat + 1), 6)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """(west, south, east, north) of the outer cell edges."""
        lo, la = self.lon_edges, self.lat_edges
        return float(lo[0]), float(la[0]), float(lo[-1]), float(la[-1])

    def cell_area_weights(self) -> FloatArray:
        """Relative cell areas (nlat, nlon): dlon * (sin(lat_n) - sin(lat_s))."""
        s = np.sin(np.deg2rad(self.lat_edges))
        return np.repeat((np.diff(s) * np.deg2rad(self.dlon))[:, None], self.nlon, axis=1)


# IMD 0.25 degree rainfall grid (Pai et al. 2014). Geometry as used by the IMD
# binary files and by imdlib 0.4.0 (util.GRIDS['r025']); checked 2026-12-03.
IMD_025 = GridSpec("imd_0.25", lon0=66.5, lat0=6.5, dlon=0.25, dlat=0.25, nlon=135, nlat=129)

# CHIRPS v3.0 global 0.05 degree grid: top-left corner (-180, 60), 7200 x 2400.
# The GeoTIFF stores the spacing as float32 (0.05000000074505806); we use the
# nominal 0.05 (the difference accumulates to < 6e-6 degrees across the globe).
CHIRPS_005_GLOBAL = GridSpec(
    "chirps_0.05", lon0=-179.975, lat0=-59.975, dlon=0.05, dlat=0.05, nlon=7200, nlat=2400
)
