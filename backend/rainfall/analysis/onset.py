"""Wet-season onset and withdrawal from daily gridded rainfall.

Method: anomalous accumulation (Liebmann & Marengo 2001, J. Climate 14:4308;
Liebmann et al. 2012, J. Climate 25:4357). For each calendar year,

    A(d) = sum_{t <= d} (R(t) - Rbar)

where Rbar is the climatological (baseline) annual-mean daily rainfall of the
location. Onset is the day after A reaches its minimum; withdrawal is the day
A reaches its maximum after onset. The calendar year (1 Jan–31 Dec) contains
the whole South Asian summer monsoon season.

This is a *gridded-data* onset. It is NOT IMD's official monsoon onset over
Kerala, which uses station rainfall, outgoing longwave radiation and wind
criteria (IMD 2006). Claims must say so.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import pandas as pd
import xarray as xr


def onset_withdrawal_year(
    daily: npt.ArrayLike, rbar: npt.ArrayLike
) -> tuple[npt.NDArray[np.float64], npt.NDArray[np.float64]]:
    """(onset_doy, withdrawal_doy), 1-based day-of-year, for a (day, ...) array of one year."""
    x = np.asarray(daily, dtype=float)
    r = np.asarray(rbar, dtype=float)
    complete = np.isfinite(x).all(axis=0) & np.isfinite(r)
    acc = np.cumsum(np.where(np.isfinite(x), x, 0.0) - r, axis=0)
    i_min = np.argmin(acc, axis=0)
    onset = i_min + 2  # day after the minimum, 1-based
    days = np.arange(x.shape[0]).reshape((-1,) + (1,) * (x.ndim - 1))
    after = np.where(days > i_min, acc, -np.inf)
    i_max = np.argmax(after, axis=0)
    withdrawal = i_max + 1
    has_season = np.isfinite(after.max(axis=0)) & (i_max > i_min)
    ok = complete & has_season
    return (
        np.where(ok, onset, np.nan).astype(float),
        np.where(ok, withdrawal, np.nan).astype(float),
    )


def onset_withdrawal(pr: xr.DataArray, base: tuple[int, int] = (1991, 2020)) -> xr.Dataset:
    """Per-year onset/withdrawal (day of year) for a daily (time, ...) DataArray."""
    b = pr.sel(time=slice(f"{base[0]}-01-01", f"{base[1]}-12-31"))
    rbar = b.mean("time").values
    years = np.unique(pr["time"].dt.year.values)
    spatial = [d for d in pr.dims if d != "time"]
    ons, wds = [], []
    for y in years:
        x = pr.sel(time=slice(f"{y}-01-01", f"{y}-12-31")).values
        o, w = onset_withdrawal_year(x, rbar)
        ons.append(o)
        wds.append(w)
    coords = {"year": years, **{d: pr[d] for d in spatial}}
    dims = ("year", *spatial)
    ds = xr.Dataset(
        {"onset_doy": (dims, np.stack(ons)), "withdrawal_doy": (dims, np.stack(wds))}, coords=coords
    )
    ds["length_days"] = ds["withdrawal_doy"] - ds["onset_doy"]
    ds.attrs["method"] = "anomalous accumulation (Liebmann et al. 2012)"
    ds.attrs["baseline"] = f"{base[0]}-{base[1]}"
    return ds


def doy_to_date(year: int, doy: float) -> str:
    ts = pd.Timestamp(year=year, month=1, day=1) + pd.Timedelta(days=int(doy) - 1)
    return str(ts.strftime("%d %b"))
