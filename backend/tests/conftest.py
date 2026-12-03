from __future__ import annotations

from pathlib import Path

import pytest

from rainfall import config


@pytest.fixture
def tmp_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point every data path at an empty temporary directory."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(config, "ZARR_DIR", tmp_path / "zarr")
    monkeypatch.setattr(config, "MANIFEST_DIR", tmp_path / "manifests")
    return tmp_path
