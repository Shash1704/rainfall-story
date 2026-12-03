"""Mann-Kendall trend test, Sen's slope and Benjamini-Hochberg FDR.

References
- Mann (1945) Econometrica 13:245–259; Kendall (1975) Rank Correlation Methods.
- Sen (1968) JASA 63:1379–1389. Slope CI after Gilbert (1987) Statistical
  Methods for Environmental Pollution Monitoring, §16.
- Benjamini & Hochberg (1995) JRSS-B 57:289–300; field-significance use with
  alpha_FDR = 0.10 following Wilks (2016) BAMS 97:2263–2273.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import numpy.typing as npt
from scipy.stats import norm


@dataclass(frozen=True)
class TrendResult:
    n: int
    s: float
    var_s: float
    z: float
    p_value: float
    tau: float
    slope: float
    """Sen's slope in units of the series per unit of t (e.g. mm/year)."""
    intercept: float
    slope_ci: tuple[float, float]
    alpha: float
    significant: bool
    direction: str  # "increasing" | "decreasing" | "no significant trend"

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def _mk_s_var(x: npt.NDArray[np.float64]) -> tuple[float, float]:
    n = x.size
    diff = x[None, :] - x[:, None]
    s = float(np.sign(diff[np.triu_indices(n, 1)]).sum())
    _, counts = np.unique(x, return_counts=True)
    ties = counts[counts > 1].astype(float)
    var = (n * (n - 1) * (2 * n + 5) - (ties * (ties - 1) * (2 * ties + 5)).sum()) / 18.0
    return s, float(var)


def mann_kendall_sen(
    y: npt.ArrayLike, t: npt.ArrayLike | None = None, alpha: float = 0.05
) -> TrendResult:
    """Original (no autocorrelation correction) Mann-Kendall test + Sen's slope.

    NaNs are dropped together with their time stamps, so gaps are handled.
    """
    yy = np.asarray(y, dtype=float)
    tt = np.arange(yy.size, dtype=float) if t is None else np.asarray(t, dtype=float)
    ok = np.isfinite(yy) & np.isfinite(tt)
    yy, tt = yy[ok], tt[ok]
    n = yy.size
    if n < 4:
        nan = float("nan")
        return TrendResult(
            n, nan, nan, nan, nan, nan, nan, nan, (nan, nan), alpha, False, "insufficient data"
        )
    s, var = _mk_s_var(yy)
    z = 0.0 if s == 0 else (s - np.sign(s)) / np.sqrt(var)
    p = float(2 * norm.sf(abs(z)))
    tau = s / (n * (n - 1) / 2)

    iu = np.triu_indices(n, 1)
    dt = tt[None, :] - tt[:, None]
    dy = yy[None, :] - yy[:, None]
    slopes = np.sort((dy[iu] / dt[iu])[dt[iu] != 0])
    slope = float(np.median(slopes))
    # Conover (1980) intercept, as in pymannkendall: median(y) - slope * median(t)
    intercept = float(np.median(yy) - slope * np.median(tt))
    # Gilbert (1987): C = z_{1-a/2} sqrt(Var S); M1 = (N - C)/2, M2 = (N + C)/2;
    # limits are the M1-th and (M2+1)-th ordered slopes (1-based), interpolated.
    big_n = slopes.size
    c = norm.ppf(1 - alpha / 2) * np.sqrt(var)
    m1, m2 = (big_n - c) / 2.0, (big_n + c) / 2.0
    ranks = np.arange(1, big_n + 1)
    lo = float(np.interp(m1, ranks, slopes))
    hi = float(np.interp(m2 + 1, ranks, slopes))
    sig = p < alpha
    direction = ("increasing" if slope > 0 else "decreasing") if sig else "no significant trend"
    return TrendResult(
        n, s, var, float(z), p, float(tau), slope, intercept, (lo, hi), alpha, bool(sig), direction
    )


def trend_grid(
    data: npt.ArrayLike, t: npt.ArrayLike, alpha: float = 0.05
) -> dict[str, npt.NDArray[np.float64]]:
    """Mann-Kendall/Sen per cell of a (time, ...) array. Returns slope, p, ci_lo, ci_hi."""
    a = np.asarray(data, dtype=float)
    flat = a.reshape(a.shape[0], -1)
    out = {k: np.full(flat.shape[1], np.nan) for k in ("slope", "p_value", "ci_lo", "ci_hi", "n")}
    for j in range(flat.shape[1]):
        col = flat[:, j]
        if np.isfinite(col).sum() < 10:
            continue
        r = mann_kendall_sen(col, t, alpha)
        out["slope"][j], out["p_value"][j] = r.slope, r.p_value
        out["ci_lo"][j], out["ci_hi"][j], out["n"][j] = r.slope_ci[0], r.slope_ci[1], r.n
    return {k: v.reshape(a.shape[1:]) for k, v in out.items()}


def benjamini_hochberg(p_values: npt.ArrayLike, q: float = 0.10) -> npt.NDArray[np.bool_]:
    """Rejections under BH-FDR at level ``q``; NaNs are ignored (never rejected)."""
    p = np.asarray(p_values, dtype=float)
    flat = p.ravel()
    ok = np.isfinite(flat)
    pv = flat[ok]
    m = pv.size
    reject = np.zeros(flat.shape, dtype=bool)
    if m == 0:
        return reject.reshape(p.shape)
    order = np.argsort(pv)
    thresh = q * np.arange(1, m + 1) / m
    below = pv[order] <= thresh
    if below.any():
        kmax = np.nonzero(below)[0].max()
        rej_ok = np.zeros(m, dtype=bool)
        rej_ok[order[: kmax + 1]] = True
        reject[np.nonzero(ok)[0]] = rej_ok
    return reject.reshape(p.shape)
