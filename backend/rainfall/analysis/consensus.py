"""Multi-source consensus and the Agreement Score (agreement_v1, PLAN §3.2).

1. Each source's period total is standardised against its own baseline
   normal: z = (x - mean) / std.  (Removes level biases between products.)
2. Category per source: dry (z < -0.4307), near normal, wet (z > +0.4307).
   +/-0.4307 are the terciles of a standard normal distribution.
3. category_agreement = n_modal / n_sources  (ties: largest group).
4. magnitude_agreement = 1 - min(CV, 1), CV = std/mean of the sources'
   absolute totals (population std, ddof=0).
5. score = round(100 * category_agreement * magnitude_agreement).
Labels: >= 75 strong, 50–74 moderate, < 50 sources disagree.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import numpy.typing as npt

VERSION = "agreement_v1"
TERCILE_Z = 0.4307
CATEGORIES = ("dry", "near normal", "wet")


def categorise(z: npt.ArrayLike) -> npt.NDArray[np.int8]:
    """-1 dry, 0 near normal, +1 wet; NaN -> -128."""
    a = np.asarray(z, dtype=float)
    c = np.where(a < -TERCILE_Z, -1, np.where(a > TERCILE_Z, 1, 0)).astype(np.int8)
    return np.where(np.isfinite(a), c, -128).astype(np.int8)


def label(score: float) -> str:
    if not np.isfinite(score):
        return "insufficient sources"
    return "strong" if score >= 75 else ("moderate" if score >= 50 else "sources disagree")


@dataclass(frozen=True)
class Agreement:
    score: float
    label: str
    category_agreement: float
    magnitude_agreement: float
    cv: float
    n_sources: int
    categories: dict[str, str]
    modal_category: str
    version: str = VERSION

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def agreement(z: dict[str, float], totals: dict[str, float]) -> Agreement:
    names = [k for k in z if np.isfinite(z[k]) and np.isfinite(totals.get(k, np.nan))]
    if len(names) < 2:
        return Agreement(
            float("nan"),
            label(float("nan")),
            float("nan"),
            float("nan"),
            float("nan"),
            len(names),
            {},
            "",
        )
    cats = categorise([z[k] for k in names])
    counts = {c: int((cats == c).sum()) for c in (-1, 0, 1)}
    modal = max(counts, key=lambda c: (counts[c], c == 0))
    cat_ag = counts[modal] / len(names)
    t = np.array([totals[k] for k in names])
    cv = float(t.std() / t.mean()) if t.mean() > 0 else float("inf")
    mag = 1.0 - min(cv, 1.0)
    score = float(round(100 * cat_ag * mag))
    return Agreement(
        score,
        label(score),
        cat_ag,
        mag,
        cv,
        len(names),
        {k: CATEGORIES[int(c) + 1] for k, c in zip(names, cats, strict=True)},
        CATEGORIES[modal + 1],
    )


def agreement_grid(z: npt.ArrayLike, totals: npt.ArrayLike) -> dict[str, npt.NDArray[np.float64]]:
    """Vectorised score for arrays shaped (n_sources, ...)."""
    zz = np.asarray(z, dtype=float)
    tt = np.asarray(totals, dtype=float)
    ok = np.isfinite(zz) & np.isfinite(tt)
    n = ok.sum(axis=0)
    cats = np.where(zz < -TERCILE_Z, -1, np.where(zz > TERCILE_Z, 1, 0))
    counts = np.stack([((cats == c) & ok).sum(axis=0) for c in (-1, 0, 1)])
    cat_ag = counts.max(axis=0) / np.maximum(n, 1)
    tm = np.where(ok, tt, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"):
        cv = np.nanstd(tm, axis=0) / np.nanmean(tm, axis=0)
    mag = 1.0 - np.minimum(np.where(np.isfinite(cv), cv, 1.0), 1.0)
    score = np.round(100 * cat_ag * mag)
    score = np.where(n >= 2, score, np.nan)
    return {
        "score": score,
        "category_agreement": np.where(n >= 2, cat_ag, np.nan),
        "magnitude_agreement": np.where(n >= 2, mag, np.nan),
        "n_sources": n.astype(float),
    }
