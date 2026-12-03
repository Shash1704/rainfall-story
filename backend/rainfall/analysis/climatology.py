"""Climatology, anomalies, seasonal totals, ranks and area means.

Baseline: 1991–2020 (WMO standard climatological normal) unless stated.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd
import xarray as xr

BASELINE: tuple[int, int] = (1991, 2020)

SEASONS: dict[str, tuple[int, ...]] = {
    "JJAS": (6, 7, 8, 9),  # Southwest monsoon (IMD convention)
    "OND": (10, 11, 12),  # Northeast / post-monsoon (IMD convention)
    "MAM": (3, 4, 5),  # Pre-monsoon
    "JF": (1, 2),  # Winter
    "ANN": tuple(range(1, 13)),
}


def seasonal_totals(monthly_total: xr.DataArray, season: str) -> xr.DataArray:
    """Sum of monthly totals (mm) over a season's months within each calendar year.

    A year is NaN unless every month of the season is present and valid.
    """
    months = SEASONS[season]
    sel = monthly_total.where(monthly_total["time"].dt.month.isin(months), drop=True)
    out = sel.groupby("time.year").sum(min_count=len(months))
    counts = sel.notnull().groupby("time.year").sum()
    return out.where(counts == len(months)).rename(f"{season}_total")


def baseline_slice(da: xr.DataArray, baseline: tuple[int, int] = BASELINE) -> xr.DataArray:
    return da.sel(year=slice(baseline[0], baseline[1]))


@dataclass(frozen=True)
class Normal:
    mean: xr.DataArray
    std: xr.DataArray
    n_years: xr.DataArray
    baseline: tuple[int, int]


def normal(
    series: xr.DataArray, baseline: tuple[int, int] = BASELINE, min_years: int = 25
) -> Normal:
    """Mean and sample standard deviation over the baseline (needs >= ``min_years``)."""
    b = baseline_slice(series, baseline)
    n = b.notnull().sum("year")
    ok = n >= min_years
    return Normal(b.mean("year").where(ok), b.std("year", ddof=1).where(ok), n, baseline)


def anomalies(series: xr.DataArray, nrm: Normal) -> dict[str, xr.DataArray]:
    """Absolute (mm), percent-of-normal (%), departure (%), standardised (z)."""
    return {
        "anomaly": series - nrm.mean,
        "pct_of_normal": 100.0 * series / nrm.mean,
        "departure_pct": 100.0 * (series - nrm.mean) / nrm.mean,
        "z": (series - nrm.mean) / nrm.std,
    }


def rank_in_record(values: npt.ArrayLike, value: float) -> dict[str, float | int]:
    """Rank of ``value`` within ``values`` (which should include it).

    rank_wettest: 1 = highest on record. percentile: share of years with
    value <= this one (100 = wettest on record).
    """
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    return {
        "n_years": int(v.size),
        "rank_wettest": int((v > value).sum() + 1),
        "rank_driest": int((v < value).sum() + 1),
        "percentile": float(100.0 * (v <= value).sum() / v.size),
    }


def area_mean(da: xr.DataArray, weights: xr.DataArray, mask: xr.DataArray) -> xr.DataArray:
    """Area-weighted mean over ``mask`` cells; NaN where any masked cell is NaN.

    Requiring every masked cell to be valid avoids a region mean silently
    changing its footprint from one time step to the next.
    """
    m = mask.astype(bool)
    w = weights.where(m, 0.0)
    vals = da.where(m)
    complete = (vals.notnull() | ~m).all(("lat", "lon"))
    out = (vals.fillna(0.0) * w).sum(("lat", "lon")) / w.sum(("lat", "lon"))
    return out.where(complete)


def anomaly_matrix(
    monthly_total: xr.DataArray, baseline: tuple[int, int] = BASELINE
) -> xr.DataArray:
    """Years x months matrix of a 1-D monthly series' departures (% of each month's normal)."""
    t = pd.DatetimeIndex(monthly_total["time"].values)
    years = np.arange(t.year.min(), t.year.max() + 1)
    m = np.full((years.size, 12), np.nan)
    m[t.year - years[0], t.month - 1] = monthly_total.values
    yrs = years[:, None]
    in_base = (yrs >= baseline[0]) & (yrs <= baseline[1])
    clim = np.nanmean(np.where(in_base, m, np.nan), axis=0)
    dep = 100.0 * (m - clim) / clim
    return xr.DataArray(
        dep,
        dims=("year", "month"),
        coords={"year": years, "month": np.arange(1, 13)},
        name="departure_pct",
        attrs={"units": "%", "baseline": f"{baseline[0]}-{baseline[1]}"},
    )
