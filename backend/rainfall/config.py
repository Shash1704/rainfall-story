"""Paths and settings. Everything is overridable through environment variables."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("RAINFALL_DATA_DIR", REPO_ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
ZARR_DIR = DATA_DIR / "zarr"
MANIFEST_DIR = DATA_DIR / "manifests"

# Identifies us to data providers. Deliberately generic: no personal details.
USER_AGENT = "rainfall-story/0.1 (research prototype; python-requests)"

HTTP_TIMEOUT_S = float(os.environ.get("RAINFALL_HTTP_TIMEOUT", "180"))
HTTP_RETRIES = int(os.environ.get("RAINFALL_HTTP_RETRIES", "4"))
