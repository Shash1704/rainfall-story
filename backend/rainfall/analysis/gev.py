"""Generalised Extreme Value fits to annual maxima, return levels and bootstrap CIs.

Convention: xi is the shape parameter of Coles (2001), *An Introduction to
Statistical Modeling of Extreme Values* (xi > 0 heavy tail). scipy's
``genextreme`` uses c = -xi. Fitting is maximum likelihood started from
Hosking's (1990) L-moment estimates; CIs are non-parametric bootstrap
percentile intervals of the return level.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import numpy.typing as npt
from scipy.special import gamma as gamma_fn
from scipy.stats import genextreme


@dataclass(frozen=True)
class GevFit:
    mu: float
    sigma: float
    xi: float
    n: int

    def return_level(self, period_years: float) -> float:
        return float(genextreme.isf(1.0 / period_years, -self.xi, self.mu, self.sigma))

    def return_period(self, value: float) -> float:
        p = float(genextreme.sf(value, -self.xi, self.mu, self.sigma))
        return float("inf") if p <= 0 else 1.0 / p

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


def lmoment_estimates(x: npt.ArrayLike) -> tuple[float, float, float]:
    """Hosking (1990) L-moment GEV estimates (mu, sigma, xi in Coles' sign)."""
    s = np.sort(np.asarray(x, dtype=float))
    n = s.size
    i = np.arange(1, n + 1)
    b0 = s.mean()
    b1 = np.sum((i - 1) / (n - 1) * s) / n
    b2 = np.sum((i - 1) * (i - 2) / ((n - 1) * (n - 2)) * s) / n
    l1, l2, l3 = b0, 2 * b1 - b0, 6 * b2 - 6 * b1 + b0
    t3 = l3 / l2
    c = 2 / (3 + t3) - np.log(2) / np.log(3)
    k = 7.8590 * c + 2.9554 * c**2  # Hosking's k = -xi
    sigma = l2 * k / ((1 - 2 ** (-k)) * gamma_fn(1 + k))
    mu = l1 - sigma * (1 - gamma_fn(1 + k)) / k
    return float(mu), float(sigma), float(-k)


def fit_gev(x: npt.ArrayLike) -> GevFit:
    a = np.asarray(x, dtype=float)
    a = a[np.isfinite(a)]
    if a.size < 10:
        raise ValueError("need at least 10 annual maxima")
    mu0, s0, xi0 = lmoment_estimates(a)
    c, loc, scale = genextreme.fit(a, -xi0, loc=mu0, scale=s0)
    return GevFit(float(loc), float(scale), float(-c), int(a.size))


@dataclass(frozen=True)
class ReturnLevel:
    period_years: float
    value: float
    ci: tuple[float, float]
    confidence: float
    n_boot: int


def return_levels(
    x: npt.ArrayLike,
    periods: tuple[float, ...] = (10, 25, 50, 100),
    n_boot: int = 1000,
    confidence: float = 0.95,
    seed: int = 20261203,
) -> tuple[GevFit, list[ReturnLevel]]:
    a = np.asarray(x, dtype=float)
    a = a[np.isfinite(a)]
    fit = fit_gev(a)
    rng = np.random.default_rng(seed)
    boots = np.full((n_boot, len(periods)), np.nan)
    for b in range(n_boot):
        try:
            f = fit_gev(rng.choice(a, size=a.size, replace=True))
            boots[b] = [f.return_level(t) for t in periods]
        except (ValueError, RuntimeError, FloatingPointError):
            continue
    lo_q, hi_q = (1 - confidence) / 2 * 100, (1 + confidence) / 2 * 100
    out = []
    for j, t in enumerate(periods):
        col = boots[:, j][np.isfinite(boots[:, j])]
        out.append(
            ReturnLevel(
                t,
                fit.return_level(t),
                (float(np.percentile(col, lo_q)), float(np.percentile(col, hi_q))),
                confidence,
                int(col.size),
            )
        )
    return fit, out
