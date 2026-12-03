"""CI check from PLAN §4: every claim's reproduce bundle recomputes its values.

Runs against the real precomputed ledger in data/; skipped on a clean clone
before ``make precompute``.
"""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from rainfall import config

BUNDLES = sorted((config.DATA_DIR / "reproduce").glob("*.zip"))
pytestmark = pytest.mark.skipif(not BUNDLES, reason="no precomputed bundles (make precompute)")


def _run(zpath: Path, tmp: Path, *args: str) -> subprocess.CompletedProcess[str]:
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp)
    return subprocess.run([sys.executable, "-I", str(tmp / "reproduce.py"), *args],
                          capture_output=True, text=True, cwd=tmp, timeout=600)


def test_every_bundle_reproduces(tmp_path: Path) -> None:
    failures = []
    for z in BUNDLES:
        d = tmp_path / z.stem
        d.mkdir()
        r = _run(z, d)
        if r.returncode != 0:
            failures.append(f"{z.stem}: {r.stdout[-600:]} {r.stderr[-600:]}")
    assert not failures, "\n".join(failures[:5])


def _find(kind: str, region: str = "india") -> Path:
    for z in BUNDLES:
        with zipfile.ZipFile(z) as f:
            c = json.loads(f.read("claim.json"))
        if c["kind"] == kind and c["region_id"] == region:
            return z
    raise LookupError(kind)


@pytest.mark.parametrize("kind", ["trend", "season_status"])
def test_from_raw_rebuilds_slice(kind: str, tmp_path: Path) -> None:
    """Recompute from the raw IMD binary files (local copies, checksums verified)."""
    r = _run(_find(kind, "kerala"), tmp_path, "--from-raw", "--raw-dir", str(config.DATA_DIR))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "raw -> slice check" in r.stdout and "PASS" in r.stdout
