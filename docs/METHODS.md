# Methods

Plain-language notes on each method, with the exact formula and the code that implements it. The `/methods` page will be generated from this file.

## Common grid

All India analysis uses **IMD's native 0.25° grid**: 135 × 129 cells, with centres from 66.5°E to 100.0°E and 6.5°N to 38.5°N. Using the gauge-based reference's own grid means it is never resampled. Other sources are moved onto it.

## Conservative regridding (`backend/rainfall/harmonise/regrid.py`)

When a fine grid such as CHIRPS (0.05°) is moved onto a coarser one such as IMD (0.25°), each new cell gets the **area-weighted average** of the fine cells that overlap it. This keeps the total amount of rain the same: nothing is invented or lost at cell edges.

On a sphere, a latitude-longitude cell has area R² · Δλ · (sin φ_north − sin φ_south). For regular grids, the overlap area between a source cell *s* and a target cell *t* therefore splits into two parts:

A_ts = (overlap in longitude) × (overlap in sin latitude)

target value = Σ A_ts · x_s / Σ A_ts, summed over source cells with valid data

This is first-order conservative remapping, the same scheme as ESMF/xESMF "conservative_normed", for the special case of rectilinear grids. We wrote it ourselves because ESMF can only be installed through conda.

- **Coverage:** the fraction of a target cell covered by valid source data. A target cell with coverage below 0.5 (for example, mostly ocean in CHIRPS) is left empty rather than estimated from a sliver of land.
- **Tests** (`backend/tests/test_regrid.py`) check:
  - a hand-computed 2×2→1 case on the sphere (2.3452994616)
  - that a constant field is preserved across the half-pixel-offset CHIRPS→IMD grids
  - that the area integral is conserved between incommensurate grids
  - the exact mean of a linear field
  - renormalisation where data are missing, and the coverage threshold

## Units and calendars

- Internally everything is in **mm/day**. CHIRPS monthly totals (mm/month) are divided by the number of days in the month; the original total is kept as `pr_total` (mm).
- An IMD monthly value counts only if **every day in the month is valid**. Otherwise it is left empty: no partial-month averages.
- IMD's rainfall day ends at 03 UTC. CHIRPS dates are UTC calendar labels. This matters only for daily comparisons and is recorded in the Zarr attributes.

*Sections on climatology, trends, extremes, SPI, return periods, onset, consensus and teleconnections are added in M3–M9.*
