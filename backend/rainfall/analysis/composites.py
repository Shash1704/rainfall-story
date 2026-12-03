"""ENSO / IOD phase classification and composite analysis with permutation tests.

ENSO (NOAA CPC): El Niño (La Niña) episodes are periods of at least five
consecutive overlapping 3-month seasons with ONI >= +0.5 (<= -0.5) °C. A
monsoon year is classed by whether its JAS season belongs to an episode.

IOD: a year is positive (negative) when the JJAS-mean DMI is >= +0.4 (<= -0.4)
°C — the ±0.4 °C threshold used by the Australian Bureau of Meteorology
(citation to be confirmed, see DATA_SOURCES §9). Applied to the NOAA PSL
HadISST DMI series.

Composite difference = mean(phase years) - mean(neutral years); two-sided
p-value from a permutation test that shuffles phase labels among the pooled
phase + neutral years.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import numpy.typing as npt
import pandas as pd

ONI_SEASONS = ["DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ"]


def parse_oni(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, sep=r"\s+")
    df.columns = [c.strip().upper() for c in df.columns]
    df["YR"] = df["YR"].astype(int)
    df["ANOM"] = df["ANOM"].astype(float)
    df["SEAS_IDX"] = df["SEAS"].map({s: i for i, s in enumerate(ONI_SEASONS)})
    return df.sort_values(["YR", "SEAS_IDX"]).reset_index(drop=True)


def oni_episodes(df: pd.DataFrame, threshold: float = 0.5, min_run: int = 5) -> pd.Series:
    """Per row: +1 El Niño episode, -1 La Niña episode, 0 neither."""
    a = df["ANOM"].to_numpy()
    out = np.zeros(a.size, dtype=int)
    for sign in (1, -1):
        hit = sign * a >= threshold
        i = 0
        while i < a.size:
            if hit[i]:
                j = i
                while j < a.size and hit[j]:
                    j += 1
                if j - i >= min_run:
                    out[i:j] = sign
                i = j
            else:
                i += 1
    return pd.Series(out, index=df.index)


def enso_phase_by_year(df: pd.DataFrame, season: str = "JAS") -> dict[int, str]:
    ep = oni_episodes(df)
    sel = df["SEAS"] == season
    names = {1: "El Niño", -1: "La Niña", 0: "Neutral"}
    return {int(y): names[int(e)] for y, e in zip(df.loc[sel, "YR"], ep[sel], strict=True)}


def parse_dmi(path: Path) -> pd.Series:
    """NOAA PSL ``dmi.had.long.data`` -> monthly Series (missing -9999 dropped)."""
    lines = path.read_text().splitlines()
    y0, y1 = (int(v) for v in lines[0].split()[:2])
    recs = {}
    for line in lines[1:]:
        parts = line.split()
        if len(parts) == 13 and parts[0].isdigit() and y0 <= int(parts[0]) <= y1:
            y = int(parts[0])
            for m, v in enumerate(parts[1:], start=1):
                val = float(v)
                if val > -999:
                    recs[pd.Timestamp(year=y, month=m, day=1)] = val
    return pd.Series(recs).sort_index()


def iod_phase_by_year(
    dmi: pd.Series, months: tuple[int, ...] = (6, 7, 8, 9), threshold: float = 0.4
) -> dict[int, str]:
    out: dict[int, str] = {}
    for y, g in dmi.groupby(dmi.index.year):
        g = g[g.index.month.isin(months)]
        if len(g) < len(months):
            continue
        m = float(g.mean())
        out[int(y)] = (
            "Positive IOD" if m >= threshold else ("Negative IOD" if m <= -threshold else "Neutral")
        )
    return out


def permutation_composite(
    values: npt.ArrayLike,
    is_phase: npt.ArrayLike,
    is_neutral: npt.ArrayLike,
    n_perm: int = 10000,
    seed: int = 20261203,
) -> dict[str, npt.NDArray[np.float64]]:
    """Composite difference and permutation p-value for (year, ...) values."""
    v = np.asarray(values, dtype=float)
    ph = np.asarray(is_phase, dtype=bool)
    ne = np.asarray(is_neutral, dtype=bool)
    pool = ph | ne
    vp = v[pool]
    lab = ph[pool]
    flat = vp.reshape(vp.shape[0], -1)
    valid = np.isfinite(flat).all(axis=0)
    f = np.where(np.isfinite(flat), flat, 0.0)
    n_ph = int(lab.sum())
    n_ne = int((~lab).sum())

    def diff(labels: npt.NDArray[np.bool_]) -> npt.NDArray[np.float64]:
        w = np.where(labels, 1.0 / n_ph, -1.0 / n_ne)
        return np.asarray(w @ f)

    obs = diff(lab)
    rng = np.random.default_rng(seed)
    exceed = np.zeros_like(obs)
    for _ in range(n_perm):
        exceed += np.abs(diff(rng.permutation(lab))) >= np.abs(obs) - 1e-12
    p = (exceed + 1) / (n_perm + 1)
    shape = vp.shape[1:]
    return {
        "difference": np.where(valid, obs, np.nan).reshape(shape),
        "p_value": np.where(valid, p, np.nan).reshape(shape),
        "phase_mean": np.where(valid, f[lab].mean(axis=0), np.nan).reshape(shape),
        "neutral_mean": np.where(valid, f[~lab].mean(axis=0), np.nan).reshape(shape),
        "n_phase": np.array(n_ph, dtype=float),
        "n_neutral": np.array(n_ne, dtype=float),
    }
