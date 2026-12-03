"""IMD rainfall-departure categories (verified 2026-12-03; see docs/DATA_SOURCES.md)."""

from __future__ import annotations

import math
from typing import Any

SOURCE = {
    "name": "India Meteorological Department — rainfall distribution category legend",
    "url": "https://mausam.imd.gov.in/Rainfall/STATE_RAINFALL_DISTRIBUTION_COUNTRY_INDIA_cd.pdf",
    "also": [
        "https://icar-crida.res.in/season_c/Jun_2025/23-June-2025.pdf",
        "https://www.moes.gov.in/sites/default/files/RS-English-165-03082021.pdf",
    ],
    "verified_on": "2026-12-03",
    "note": ("IMD category scheme applied to departures from our 1991–2020 IMD-grid normal; "
             "departure rounded to the nearest whole percent before classifying."),
}

# (code, name, lower bound inclusive, upper bound inclusive), departure in whole %
CATEGORIES: list[dict[str, Any]] = [
    {"code": "LE", "name": "Large Excess", "min": 60, "max": None, "family": "excess"},
    {"code": "E", "name": "Excess", "min": 20, "max": 59, "family": "excess"},
    {"code": "N", "name": "Normal", "min": -19, "max": 19, "family": "normal"},
    {"code": "D", "name": "Deficient", "min": -59, "max": -20, "family": "deficient"},
    {"code": "LD", "name": "Large Deficient", "min": -99, "max": -60, "family": "deficient"},
    {"code": "NR", "name": "No Rain", "min": -100, "max": -100, "family": "deficient"},
]
ND = {"code": "ND", "name": "Not available", "min": None, "max": None, "family": "none"}


def round_half_away(x: float) -> int:
    return int(math.copysign(math.floor(abs(x) + 0.5), x))


def classify(departure_pct: float | None) -> dict[str, Any]:
    if departure_pct is None or not math.isfinite(departure_pct):
        return ND
    d = round_half_away(departure_pct)
    for c in CATEGORIES:
        lo = c["min"] if c["min"] is not None else -math.inf
        hi = c["max"] if c["max"] is not None else math.inf
        if lo <= d <= hi:
            return c
    return ND
