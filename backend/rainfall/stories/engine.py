"""Story Engine: ranks claims by notability and assembles scrollytelling chapters.

Narrative text is ONLY the rendered statements of claims. Headings are fixed
strings without numbers. Every story passes the number validator: each number
in its title, headings, big numbers and text must equal a formatted value of a
claim in that chapter, or the build fails.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from rainfall import store
from rainfall.claims.model import Claim, numbers_in, validate_text

HEADINGS = {
    "season_status": "This year's monsoon",
    "extreme_event": "The heaviest day",
    "trend": "The long view",
    "trend_consensus": "Do the datasets agree on the trend?",
    "extremes_trend": "Fewer rainy days, heavier downpours?",
    "onset_trend": "When the rains come and go",
    "enso_composite": "The Pacific connection",
    "iod_composite": "The Indian Ocean connection",
    "spi": "Drought or surplus?",
    "station_check": "How we know: checking against rain gauges",
    "forecast": "Could we have seen it coming?",
}

BIG_NUMBER = {
    "season_status": ("pct_of_normal", "% of normal"),
    "extreme_event": ("value", "mm in one day"),
    "trend": ("slope", "mm per decade"),
    "trend_consensus": ("n_same", "datasets agree on the sign"),
    "extremes_trend": ("heavy_slope", "heavy-rain days per decade"),
    "onset_trend": ("onset_slope", "days per decade (onset)"),
    "enso_composite": ("diff", "percentage points vs neutral"),
    "iod_composite": ("diff", "percentage points vs neutral"),
    "spi": ("spi", "SPI"),
    "station_check": ("median_bias", "% median bias vs gauges"),
    "forecast": ("forecast_pct", "% of normal, forecast before June"),
}

MAX_CHAPTERS = 7


class StoryValidationError(ValueError):
    pass


def _family(kind: str) -> str:
    return kind.split("_")[0] + "_composite" if kind.endswith("_composite") else kind


def _chapter(kind: str, claims: list[Claim], region: dict[str, Any]) -> dict[str, Any]:
    lead = claims[0]
    key, unit = BIG_NUMBER[kind]
    big = lead.formatted()[key]
    center = lead.extent.point or region["centroid"]
    ch = {
        "id": f"{kind}-{lead.id[:8]}",
        "kind": kind,
        "heading": HEADINGS[kind],
        "big_number": {"claim_id": lead.id, "key": key, "text": big, "unit": unit},
        "text": [c.render() for c in claims],
        "claim_ids": [c.id for c in claims],
        "chart": {"claim_id": lead.id, **lead.chart},
        "camera": {"lon": center[0], "lat": center[1],
                   "zoom": 2.2 if region["id"] == "india" else 3.2},
        "provisional": any(c.provisional for c in claims),
    }
    if kind == "season_status":
        ch["agreement_claim_id"] = next((c.id for c in claims if c.agreement), None)
    return ch


def validate_story(story: dict[str, Any], claims: dict[str, Claim]) -> None:
    title_claims = [claims[i] for i in story["title_claim_ids"]]
    bad = validate_text(story["title"], title_claims)
    for ch in story["chapters"]:
        cl = [claims[i] for i in ch["claim_ids"]]
        if numbers_in(ch["heading"]):
            bad.append(f"heading has numbers: {ch['heading']}")
        bad += validate_text(" ".join(ch["text"]) + " " + ch["big_number"]["text"], cl)
    if bad:
        raise StoryValidationError(f"story {story['id']}: unsupported numbers {bad}")


def build_story(region_id: str, claims: list[Claim]) -> dict[str, Any] | None:
    region = store.region(region_id)
    by_kind: dict[str, list[Claim]] = defaultdict(list)
    for c in claims:
        by_kind[c.kind].append(c)
    status = by_kind.get("season_status")
    if not status:
        return None
    chapters = []
    opening = status[:1] + by_kind.get("season_rank", [])[:1] + by_kind.get(
        "season_consensus", [])[:1]
    chapters.append(_chapter("season_status", opening, region))
    # remaining families, best claim per family, ordered by notability
    fams: dict[str, list[Claim]] = defaultdict(list)
    for c in claims:
        f = _family(c.kind)
        if f in HEADINGS and f not in ("season_status", "station_check"):
            fams[f].append(c)
    ranked = sorted(((max(v, key=lambda c: c.notability), f) for f, v in fams.items()),
                    key=lambda t: -t[0].notability)
    # The long view is always told (a null trend is a finding), right after the opening.
    # The forecast is always told too: "could we have predicted it?" (skill or no skill).
    first = ("trend", "forecast")
    ranked = [t for f in first for t in ranked if t[1] == f] + [
        t for t in ranked if t[1] not in first]
    for lead, fam in ranked[: MAX_CHAPTERS - 2]:
        extra = [c for c in fams[fam] if c.id != lead.id and c.notability >= 0.5 * lead.notability]
        chapters.append(_chapter(fam, [lead] + extra[:1], region))
    if by_kind.get("station_check"):
        chapters.append(_chapter("station_check", by_kind["station_check"], region))
    lead = status[0]
    story = {
        "id": f"{region_id}-monsoon",
        "region_id": region_id,
        "title": "{region}: the {year} monsoon in context".format(
            region=region["name"], year=lead.formatted()["season_year"]),
        "title_claim_ids": [lead.id],
        "subtitle": "Every number below comes from a claim you can open, check and reproduce.",
        "chapters": chapters,
        "camera": {"lon": region["centroid"][0], "lat": region["centroid"][1]},
    }
    validate_story(story, {c.id: c for c in claims})
    return story


def build_stories(claims: list[Claim]) -> list[dict[str, Any]]:
    by_region: dict[str, list[Claim]] = defaultdict(list)
    for c in claims:
        by_region[c.region_id].append(c)
    out = []
    for rid, cl in by_region.items():
        s = build_story(rid, cl)
        if s:
            out.append(s)
    return out
