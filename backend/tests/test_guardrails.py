"""Project rules enforced as tests (CLAUDE.md §Non-negotiable rules)."""

from __future__ import annotations

import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PKG = BACKEND / "rainfall"
FIXTURES = BACKEND / "tests" / "fixtures"


def test_package_never_imports_tests_or_fixtures() -> None:
    pat = re.compile(r"^\s*(from|import)\s+tests\b|fixtures", re.M)
    offenders = [str(p) for p in PKG.rglob("*.py") if pat.search(p.read_text())]
    assert offenders == []


def test_fixtures_are_labelled() -> None:
    for p in FIXTURES.rglob("*"):
        if p.is_file() and p.name != "README.md":
            head = p.read_bytes()[:4096].decode("utf-8", "ignore")
            assert (
                "SYNTHETIC" in p.name
                or "REFERENCE" in p.name
                or "SYNTHETIC" in head
                or "REFERENCE" in head
            ), f"unlabelled fixture {p}"
