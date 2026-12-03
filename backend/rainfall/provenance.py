"""Provenance: per-file manifest entries for every raw file we store.

Manifests are append-only JSON-lines files in ``data/manifests/<source>.jsonl``
(committed to git, unlike the data). The latest entry for a ``local_path`` wins.
"""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from rainfall import config


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


class ManifestEntry(BaseModel):
    source: str
    dataset: str
    version: str
    url: str
    request: dict[str, Any] = Field(default_factory=dict)
    """How the file was requested (method, form fields, window...)."""
    local_path: str
    """Path relative to the data directory."""
    bytes: int
    sha256: str
    accessed: str
    remote: dict[str, Any] = Field(default_factory=dict)
    """Identity of the remote object: ETag, Last-Modified, Content-Length."""
    notes: str = ""


_LOCK = threading.Lock()


def manifest_path(source: str, manifest_dir: Path | None = None) -> Path:
    return (manifest_dir or config.MANIFEST_DIR) / f"{source}.jsonl"


def append(entry: ManifestEntry, manifest_dir: Path | None = None) -> None:
    path = manifest_path(entry.source, manifest_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK, path.open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")


def load(source: str, manifest_dir: Path | None = None) -> dict[str, ManifestEntry]:
    """Latest manifest entry per local path."""
    path = manifest_path(source, manifest_dir)
    out: dict[str, ManifestEntry] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            e = ManifestEntry.model_validate(json.loads(line))
            out[e.local_path] = e
    return out


def verify(entry: ManifestEntry, data_dir: Path | None = None) -> bool:
    """True if the local file exists and matches the recorded size and checksum."""
    p = (data_dir or config.DATA_DIR) / entry.local_path
    return p.exists() and p.stat().st_size == entry.bytes and sha256_file(p) == entry.sha256


def digest(entries: list[ManifestEntry]) -> str:
    """One checksum summarising a set of input files (stored in Zarr attrs)."""
    h = hashlib.sha256()
    for e in sorted(entries, key=lambda e: e.local_path):
        h.update(f"{e.local_path}:{e.sha256}\n".encode())
    return h.hexdigest()
