"""Forecast model: known-answer ridge checks and leakage-free walk-forward. SYNTHETIC data."""

import numpy as np
import pandas as pd

from rainfall.analysis import forecast as fc


def _synthetic(n: int = 70, noise: float = 5.0, seed: int = 1) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    years = np.arange(1951, 1951 + n + 1)
    df = pd.DataFrame({"oni_mam": rng.normal(0, 1, years.size),
                       "oni_tend": rng.normal(0, 1, years.size),
                       "dmi_mam": rng.normal(0, 0.3, years.size),
                       "pre_mm": rng.uniform(50, 150, years.size)}, index=years)
    df["jjas_mm"] = 800 - 60 * df.oni_tend + 10 * df.dmi_mam + rng.normal(0, noise, years.size)
    return df


def test_ridge_zero_penalty_is_ols() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=(50, 3))
    y = 2 + x @ np.array([1.0, -2.0, 0.5])
    b, mu, sd, ym = fc.ridge_fit(x, y, 0.0)
    assert np.allclose(fc.ridge_predict(x, b, mu, sd, ym), y)


def test_walk_forward_learns_signal_and_beats_climatology() -> None:
    df = _synthetic()
    target = int(df.index.max())
    r = fc.walk_forward(df, target, 1951, 1981)
    assert r.msss > 0.9 and r.r > 0.95
    assert abs(r.beta_std["oni_tend"]) == max(abs(v) for v in r.beta_std.values())
    assert r.lo_mm < r.forecast_mm < r.hi_mm


def test_no_future_leakage() -> None:
    """Changing the target year's outcome must not change any backtest prediction."""
    df = _synthetic()
    target = int(df.index.max())
    a = fc.walk_forward(df, target, 1951, 1981)
    df2 = df.copy()
    df2.loc[target, "jjas_mm"] = 1e6
    b = fc.walk_forward(df2, target, 1951, 1981)
    assert a.forecast_mm == b.forecast_mm
    assert np.allclose(a.table["predicted_mm"].dropna(), b.table["predicted_mm"].dropna())


def test_noise_only_has_no_skill() -> None:
    df = _synthetic(noise=1.0)
    df["jjas_mm"] = 800 + np.random.default_rng(7).normal(0, 80, len(df))
    r = fc.walk_forward(df, int(df.index.max()), 1951, 1981)
    assert r.msss < 0.15
