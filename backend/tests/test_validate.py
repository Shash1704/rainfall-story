"""Parser tests for `rainfall validate`, on SYNTHETIC text fixtures (never served)."""

from __future__ import annotations

from pathlib import Path

from rainfall import validate

FIX = Path(__file__).parent / "fixtures"
SYNTHETIC_SEASON = (FIX / "SYNTHETIC_imd_season_report.txt").read_text()
SYNTHETIC_LPA = (FIX / "SYNTHETIC_imd_normals.txt").read_text()



def test_parse_season_uses_monthly_table_not_earlier_mentions() -> None:
    r = validate.parse_season(SYNTHETIC_SEASON)
    assert (r["lpa"], r["actual"], r["pct"]) == (800.0, 720.0, 90.0)
    assert [r[m] for m in validate.MONTHS] == [90.0, 330.0, 200.0, 100.0]
    assert r["rank"][:2] == (7, "lowest")


def test_parse_lpa_takes_the_1971_2020_column() -> None:
    r = validate.parse_lpa(SYNTHETIC_LPA)
    assert r["jjas"] == 812.5
    assert [r[m] for m in validate.MONTHS] == [111.1, 222.2, 333.3, 444.4]


def test_check_status() -> None:
    ok = validate.Check("a", "a", 100.0, 102.0, "mm", 3.0, "d", "u", "q")
    bad = validate.Check("b", "b", 100.0, 104.0, "mm", 3.0, "d", "u", "q")
    info = validate.Check("c", "c", 10.0, 12.0, "rank", None, "d", "u", "q")
    assert (ok.status, bad.status, info.status) == ("pass", "fail", "info")
