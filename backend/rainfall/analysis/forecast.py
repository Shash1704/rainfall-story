"""Seasonal (JJAS) rainfall forecast from predictors known by the end of May.

Model: ridge regression on standardised predictors. The ridge penalty is chosen
on the training years only, by closed-form leave-one-out error. Everything is
numpy so the standalone reproduce script can recompute it exactly.

Predictors for season year ``y`` (all available before 1 June of ``y``):

- ``oni_mam``  ONI anomaly for Mar-Apr-May of ``y`` (ENSO state)
- ``oni_tend`` ONI(MAM y) - ONI(DJF y): is El Niño / La Niña developing?
- ``dmi_mam``  mean DMI over Mar-May of ``y`` (Indian Ocean Dipole state)
- ``pre_dep``  Mar-May rainfall of the region, % departure from its mean
               over the training years (clipped to [-100, 300])

Evaluation is a walk-forward backtest: each test year is predicted by a model
fitted only on earlier years, and compared with a climatology forecast (the
mean of those same earlier years). No information from the test year or later
enters either forecast.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import pandas as pd

FEATURES = ["oni_mam", "oni_tend", "dmi_mam", "pre_dep"]
FEATURE_LABELS = {
    "oni_mam": "spring ENSO state",
    "oni_tend": "ENSO tendency",
    "dmi_mam": "spring Indian Ocean Dipole",
    "pre_dep": "pre-monsoon rain",
}
LAMBDAS = (0.1, 0.3, 1.0, 3.0, 10.0, 30.0, 100.0)
PI_LEVEL = 80

Arr = npt.NDArray[np.float64]


def build_features(oni: pd.DataFrame, dmi: pd.Series, monthly_mm: pd.Series) -> pd.DataFrame:
    """Raw predictors by year. ``monthly_mm`` is the region's monthly total (mm)."""
    o = oni.pivot_table(index="YR", columns="SEAS", values="ANOM")
    feat = pd.DataFrame(index=o.index.astype(int))
    feat["oni_mam"] = o.get("MAM")
    feat["oni_tend"] = o.get("MAM") - o.get("DJF")
    d = dmi[dmi.index.month.isin((3, 4, 5))]
    dc = d.groupby(d.index.year).count()
    feat["dmi_mam"] = d.groupby(d.index.year).mean()[dc == 3]
    m = monthly_mm[monthly_mm.index.month.isin((3, 4, 5))]
    mc = m.groupby(m.index.year).count()
    feat["pre_mm"] = m.groupby(m.index.year).sum()[mc == 3]
    feat.index.name = "year"
    return feat


def pre_departure(pre_mm: Arr, train_mean: float) -> Arr:
    if not np.isfinite(train_mean) or train_mean <= 0:
        return np.zeros_like(pre_mm)
    return np.clip(100.0 * (pre_mm - train_mean) / train_mean, -100.0, 300.0)


def _design(df: pd.DataFrame, train: npt.NDArray[np.bool_]) -> Arr:
    pre_mean = float(df.loc[train, "pre_mm"].mean())
    x = df[["oni_mam", "oni_tend", "dmi_mam"]].to_numpy(float)
    pre = pre_departure(df["pre_mm"].to_numpy(float), pre_mean)
    return np.column_stack([x, pre])


def ridge_fit(x: Arr, y: Arr, lam: float) -> tuple[Arr, Arr, Arr, float]:
    """Standardise x, centre y, solve ridge. Returns (beta_std, mu, sd, y_mean)."""
    mu, sd = x.mean(axis=0), x.std(axis=0)
    sd = np.where(sd > 0, sd, 1.0)
    z = (x - mu) / sd
    ym = float(y.mean())
    beta = np.linalg.solve(z.T @ z + lam * np.eye(z.shape[1]), z.T @ (y - ym))
    return beta, mu, sd, ym


def ridge_predict(x: Arr, beta: Arr, mu: Arr, sd: Arr, ym: float) -> Arr:
    return np.asarray(ym + ((x - mu) / sd) @ beta, dtype=float)


def choose_lambda(x: Arr, y: Arr, lambdas: tuple[float, ...] = LAMBDAS) -> float:
    """Ridge penalty with the lowest closed-form leave-one-out squared error."""
    mu, sd = x.mean(axis=0), x.std(axis=0)
    sd = np.where(sd > 0, sd, 1.0)
    z = (x - mu) / sd
    n = z.shape[0]
    # centring y is equivalent to an unpenalised intercept: hat = 1/n + Z(Z'Z+λI)^-1 Z'
    yc = y - y.mean()
    best, best_err = lambdas[0], np.inf
    for lam in lambdas:
        a = np.linalg.solve(z.T @ z + lam * np.eye(z.shape[1]), z.T)
        h = z @ a + 1.0 / n
        resid = yc - z @ (a @ yc)
        err = float(np.mean((resid / (1.0 - np.diag(h))) ** 2))
        if err < best_err - 1e-12:
            best, best_err = lam, err
    return best


@dataclass
class ForecastResult:
    table: pd.DataFrame          # year, features, observed, predicted, climatology
    forecast_mm: float
    lo_mm: float
    hi_mm: float
    msss: float                  # 1 - MSE_model / MSE_climatology over the backtest
    r: float
    hit_rate: float              # % of test years in the right tercile
    rmse_model: float
    rmse_clim: float
    lam: float
    beta_std: dict[str, float]
    n_train: int
    n_test: int


def _tercile(v: float, ref: Arr) -> int:
    lo, hi = np.percentile(ref, [100 / 3, 200 / 3])
    return -1 if v < lo else (1 if v > hi else 0)


def walk_forward(df: pd.DataFrame, target_year: int, train_start: int, test_start: int,
                 min_train: int = 25) -> ForecastResult:
    """``df``: index year, columns FEATURES-raw (oni_mam, oni_tend, dmi_mam, pre_mm) + jjas_mm.

    Years before ``target_year`` with every column present are the history. The
    backtest predicts each history year >= ``test_start`` from the years before it.
    """
    df = df.sort_index()
    hist = df[(df.index >= train_start) & (df.index < target_year)].dropna()
    years = hist.index.to_numpy()
    y = hist["jjas_mm"].to_numpy(float)
    rows = []
    for i, yr in enumerate(years):
        if yr < test_start or i < min_train:
            continue
        tr = np.zeros(len(years), bool)
        tr[:i] = True
        x = _design(hist, tr)
        lam = choose_lambda(x[tr], y[tr])
        b, mu, sd, ym = ridge_fit(x[tr], y[tr], lam)
        pred = float(ridge_predict(x[i:i + 1], b, mu, sd, ym)[0])
        rows.append({"year": int(yr), "predicted_mm": pred, "climatology_mm": ym,
                     "hit": _tercile(pred, y[tr]) == _tercile(y[i], y[tr])})
    bt = pd.DataFrame(rows).set_index("year")
    obs = hist.loc[bt.index, "jjas_mm"].to_numpy(float)
    pm, cm = bt["predicted_mm"].to_numpy(float), bt["climatology_mm"].to_numpy(float)
    mse_m, mse_c = float(np.mean((obs - pm) ** 2)), float(np.mean((obs - cm) ** 2))
    resid = obs - pm

    # final model on all history, applied to the target year
    tr_all = np.ones(len(years), bool)
    full = pd.concat([hist, df.loc[[target_year]]]) if target_year in df.index else hist
    x_all = _design(full, np.r_[tr_all, np.zeros(len(full) - len(years), bool)])
    lam = choose_lambda(x_all[: len(years)], y)
    b, mu, sd, ym = ridge_fit(x_all[: len(years)], y, lam)
    if target_year not in df.index or not np.isfinite(x_all[-1]).all():
        raise ValueError(f"predictors for {target_year} are incomplete")
    fc = float(ridge_predict(x_all[-1:], b, mu, sd, ym)[0])
    q = (100 - PI_LEVEL) / 2
    lo_r, hi_r = np.percentile(resid, [q, 100 - q])

    table = hist.copy()
    table["predicted_mm"] = bt["predicted_mm"]
    table["climatology_mm"] = bt["climatology_mm"]
    tgt = df.loc[[target_year]].copy()
    tgt["predicted_mm"] = fc
    table = pd.concat([table, tgt])
    table.index.name = "year"
    return ForecastResult(
        table=table, forecast_mm=fc, lo_mm=fc + float(lo_r), hi_mm=fc + float(hi_r),
        msss=1.0 - mse_m / mse_c, r=float(np.corrcoef(pm, obs)[0, 1]),
        hit_rate=100.0 * float(bt["hit"].mean()), rmse_model=mse_m ** 0.5,
        rmse_clim=mse_c ** 0.5, lam=lam,
        beta_std={f: float(v) for f, v in zip(FEATURES, b, strict=True)},
        n_train=len(years), n_test=len(bt))
