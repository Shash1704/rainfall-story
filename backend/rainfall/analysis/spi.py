"""Standardized Precipitation Index (McKee, Doesken & Kleist 1993).

Gamma distribution fitted per calendar month to k-month accumulated totals over
the calibration period, using Thom's (1958) approximation to the MLE — the same
estimator as the `climate-indices` package (cross-checked in the tests).
Zeros: H(x) = q + (1 - q) G(x), q = share of zeros in the calibration values.
SPI = Phi^-1(H), clipped to [-3.09, 3.09] (as climate-indices).
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
from scipy.stats import gamma, norm

SPI_LIMIT = 3.09


def accumulate(monthly: npt.ArrayLike, scale: int) -> npt.NDArray[np.float64]:
    """Trailing k-month sums along axis 0; first k-1 entries NaN; NaN propagates."""
    x = np.asarray(monthly, dtype=float)
    if scale == 1:
        return x.copy()
    out = np.full_like(x, np.nan)
    c = np.nancumsum(np.where(np.isfinite(x), x, 0.0), axis=0)
    nan_c = np.cumsum(~np.isfinite(x), axis=0)
    for i in range(scale - 1, x.shape[0]):
        prev = c[i - scale] if i >= scale else 0.0
        prev_n = nan_c[i - scale] if i >= scale else 0
        s = c[i] - prev
        bad = (nan_c[i] - prev_n) > 0
        out[i] = np.where(bad, np.nan, s)
    return out


def spi(
    monthly: npt.ArrayLike, scale: int, start_year: int, calibration: tuple[int, int] = (1991, 2020)
) -> npt.NDArray[np.float64]:
    """SPI for a monthly series (time first, starting in January of ``start_year``)."""
    x = np.asarray(monthly, dtype=float)
    acc = accumulate(x, scale)
    nt = acc.shape[0]
    years = start_year + np.arange(nt) // 12
    months = np.arange(nt) % 12
    out = np.full_like(acc, np.nan)
    cal = (years >= calibration[0]) & (years <= calibration[1])
    for m in range(12):
        sel = months == m
        cv = acc[sel & cal]
        with np.errstate(divide="ignore", invalid="ignore"):
            valid = np.isfinite(cv)
            nvalid = valid.sum(axis=0)
            zeros = (cv == 0) & valid
            q = np.where(nvalid > 0, zeros.sum(axis=0) / np.maximum(nvalid, 1), np.nan)
            pos = np.where(valid & (cv > 0), cv, np.nan)
            mean = np.nanmean(pos, axis=0)
            a = np.log(mean) - np.nanmean(np.log(pos), axis=0)
            alpha = (1 + np.sqrt(1 + 4 * a / 3)) / (4 * a)
            beta = mean / alpha
            vals = acc[sel]
            g = gamma.cdf(vals, a=alpha, scale=beta)
            h = q + (1 - q) * np.where(vals > 0, g, 0.0)
            z = norm.ppf(h)
        out[sel] = np.clip(np.where(np.isfinite(vals), z, np.nan), -SPI_LIMIT, SPI_LIMIT)
    return out
