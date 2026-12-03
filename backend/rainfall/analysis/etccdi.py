"""ETCCDI precipitation indices (annual), following the definitions of the
Expert Team on Climate Change Detection and Indices (Zhang et al. 2011,
WIREs Clim Change 2:851–870; http://etccdi.pacificclimate.org/list_27_indices.shtml).

Wet day: PR >= 1 mm. Percentile thresholds (R95p, R99p) use wet days of the
base period; ETCCDI's default base is 1961–1990, we use 1991–2020 for
consistency with the rest of the app (stated in every claim).
Years with any missing day are NaN (strict completeness).
Dry/wet spells are counted within each calendar year (spells crossing
1 January are split) — documented simplification.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import xarray as xr

WET_DAY_MM = 1.0
INDICES = ("PRCPTOT", "Rx1day", "Rx5day", "R95p", "R99p", "SDII", "CDD", "CWD")
UNITS = {
    "PRCPTOT": "mm",
    "Rx1day": "mm",
    "Rx5day": "mm",
    "R95p": "mm",
    "R99p": "mm",
    "SDII": "mm/day",
    "CDD": "days",
    "CWD": "days",
}


def _max_run(mask: npt.NDArray[np.bool_]) -> npt.NDArray[np.float64]:
    """Longest run of True along axis 0 for every column."""
    run = np.zeros(mask.shape[1:], dtype=np.int32)
    best = np.zeros(mask.shape[1:], dtype=np.int32)
    for t in range(mask.shape[0]):
        run = np.where(mask[t], run + 1, 0)
        np.maximum(best, run, out=best)
    return best.astype(float)


def wet_day_percentiles(
    pr: xr.DataArray, base: tuple[int, int] = (1991, 2020), qs: tuple[float, ...] = (95.0, 99.0)
) -> dict[float, xr.DataArray]:
    b = pr.sel(time=slice(f"{base[0]}-01-01", f"{base[1]}-12-31"))
    wet = b.where(b >= WET_DAY_MM)
    return {q: wet.quantile(q / 100.0, dim="time", skipna=True).drop_vars("quantile") for q in qs}


def annual_indices(pr: xr.DataArray, base: tuple[int, int] = (1991, 2020)) -> xr.Dataset:
    """All eight indices per calendar year for a daily (time, ...) DataArray in mm/day."""
    pct = wet_day_percentiles(pr, base)
    rx5 = pr.rolling(time=5, min_periods=5).sum()
    years = np.unique(pr["time"].dt.year.values)
    spatial = [d for d in pr.dims if d != "time"]
    res: dict[str, list[npt.NDArray[np.float64]]] = {k: [] for k in INDICES}
    for y in years:
        sl = slice(f"{y}-01-01", f"{y}-12-31")
        x = pr.sel(time=sl).values.astype(float)
        complete = np.isfinite(x).all(axis=0)
        wet = x >= WET_DAY_MM
        nwet = wet.sum(axis=0)
        prcptot = np.where(wet, x, 0.0).sum(axis=0)
        p95, p99 = pct[95.0].values, pct[99.0].values
        vals = {
            "PRCPTOT": prcptot,
            "Rx1day": np.nanmax(np.where(np.isfinite(x), x, -np.inf), axis=0),
            "Rx5day": np.nanmax(
                np.where(np.isfinite(r := rx5.sel(time=sl).values), r, -np.inf), axis=0
            ),
            "R95p": np.where(wet & (x > p95), x, 0.0).sum(axis=0),
            "R99p": np.where(wet & (x > p99), x, 0.0).sum(axis=0),
            "SDII": np.where(nwet > 0, prcptot / np.maximum(nwet, 1), np.nan),
            "CDD": _max_run(np.isfinite(x) & ~wet),
            "CWD": _max_run(wet),
        }
        for k, v in vals.items():
            v = np.where(complete, v, np.nan)
            v = np.where(np.isinf(v), np.nan, v)
            res[k].append(v)
    coords = {"year": years, **{d: pr[d] for d in spatial}}
    ds = xr.Dataset({k: (("year", *spatial), np.stack(v)) for k, v in res.items()}, coords=coords)
    for k in INDICES:
        ds[k].attrs["units"] = UNITS[k]
    ds.attrs.update(
        wet_day_mm=WET_DAY_MM,
        percentile_base=f"{base[0]}-{base[1]}",
        spells="within calendar year",
        completeness="year NaN if any day missing",
    )
    return ds
