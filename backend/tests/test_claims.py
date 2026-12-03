"""Claim model, number validator and story validation (SYNTHETIC claims)."""

from __future__ import annotations

import pytest

from rainfall.claims.model import (
    Claim,
    Extent,
    Method,
    Reproduce,
    SourceRef,
    numbers_in,
    template_has_literal_numbers,
    validate_text,
)


def make_claim(**over: object) -> Claim:
    base: dict[str, object] = dict(
        id="c1", kind="season_status", region_id="r",
        statement_template="{region} got {total} mm, {pct}% of normal in {year}.",
        values={"region": "Testland", "total": 1234.56, "pct": 88.04, "year": 2026},
        formats={"total": "{:,.1f}", "pct": "{:.1f}", "year": "{}"},
        unit="mm", method=Method(name="pct_of_normal"),
        sources=[SourceRef(source_id="imd", dataset="SYNTHETIC", version="0", doi_or_url="x",
                           accessed="2026-12-03")],
        extent=Extent(region_id="r", region_name="Testland", bbox=[0, 0, 1, 1],
                      time=["1991-01-01", "2026-12-31"]),
        reproduce=Reproduce(query_hash="h", script_path="/x"), computed_at="t", code_version="v")
    base.update(over)
    return Claim.model_validate(base)


def test_render_uses_formats() -> None:
    assert make_claim().render() == "Testland got 1,234.6 mm, 88.0% of normal in 2026."


def test_numbers_extraction_normalises() -> None:
    assert numbers_in("a −3.50 and +1,234.6 and 2026 and x2") == ["-3.5", "1234.6", "2026"]


def test_validator_accepts_rendered_text_and_rejects_invented_numbers() -> None:
    c = make_claim()
    assert validate_text(c.render(), [c]) == []
    assert validate_text("Testland got 1,234.6 mm, about 90% of normal.", [c]) == ["90"]
    assert validate_text("Rainfall fell by 12 mm.", [c]) == ["12"]


def test_template_literal_number_guard() -> None:
    assert template_has_literal_numbers("since 1901 it rained {x}")
    assert not template_has_literal_numbers("since {start_year} it rained {x}")


def test_story_validation_rejects_numbers_not_in_claims() -> None:
    from rainfall.stories.engine import StoryValidationError, validate_story

    c = make_claim()
    good = {"id": "s", "title": "Testland in 2026", "title_claim_ids": ["c1"],
            "chapters": [{"heading": "This year", "claim_ids": ["c1"], "text": [c.render()],
                          "big_number": {"text": "88.0"}}]}
    validate_story(good, {"c1": c})
    bad = {**good, "chapters": [{**good["chapters"][0], "big_number": {"text": "91.0"}}]}
    with pytest.raises(StoryValidationError):
        validate_story(bad, {"c1": c})
    bad2 = {**good, "chapters": [{**good["chapters"][0], "heading": "Top 10 facts"}]}
    with pytest.raises(StoryValidationError):
        validate_story(bad2, {"c1": c})
