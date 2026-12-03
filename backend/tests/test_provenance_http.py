"""Manifests, checksums and the downloader, against a local HTTP server
serving SYNTHETIC bytes."""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from rainfall import provenance
from rainfall.ingest import http

PAYLOAD = b"SYNTHETIC" * 1000


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", '"abc"')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        self._send(PAYLOAD if self.path == "/file" else b"")

    def do_POST(self) -> None:  # noqa: N802
        n = int(self.headers.get("Content-Length", 0))
        form = self.rfile.read(n).decode()
        self._send(PAYLOAD if form == "rain=2024" else b"")

    def log_message(self, *a: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[str]:
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_fetch_writes_atomically_with_checksum(server: str, tmp_path: Path) -> None:
    d = http.fetch(f"{server}/file", tmp_path / "a.bin", expected_bytes=len(PAYLOAD), retries=0)
    assert d.bytes == len(PAYLOAD)
    assert d.sha256 == hashlib.sha256(PAYLOAD).hexdigest()
    assert d.remote["ETag"] == '"abc"'
    assert (tmp_path / "a.bin").read_bytes() == PAYLOAD
    assert not list(tmp_path.glob("*.part"))


def test_fetch_post_form(server: str, tmp_path: Path) -> None:
    d = http.fetch(server, tmp_path / "p.bin", method="POST", data={"rain": "2024"}, retries=0)
    assert d.bytes == len(PAYLOAD)


def test_empty_reply_raises_and_leaves_nothing(server: str, tmp_path: Path) -> None:
    with pytest.raises(http.EmptyResponseError):
        http.fetch(server, tmp_path / "e.bin", method="POST", data={"rain": "2099"}, retries=0)
    assert not list(tmp_path.iterdir())


def test_size_mismatch_raises_and_leaves_nothing(server: str, tmp_path: Path) -> None:
    with pytest.raises(http.DownloadError, match="unexpected size"):
        http.fetch(f"{server}/file", tmp_path / "s.bin", expected_bytes=5, retries=0)
    assert not list(tmp_path.iterdir())


def _entry(rel: str, data: bytes, sha: str | None = None) -> provenance.ManifestEntry:
    return provenance.ManifestEntry(
        source="t",
        dataset="SYNTHETIC",
        version="0",
        url="http://x",
        local_path=rel,
        bytes=len(data),
        sha256=sha or hashlib.sha256(data).hexdigest(),
        accessed=provenance.utc_now(),
    )


def test_manifest_roundtrip_latest_wins_and_verify(tmp_path: Path) -> None:
    (tmp_path / "f.bin").write_bytes(b"SYNTHETIC-1")
    provenance.append(_entry("f.bin", b"old", sha="0" * 64), tmp_path)
    provenance.append(_entry("f.bin", b"SYNTHETIC-1"), tmp_path)
    loaded = provenance.load("t", tmp_path)
    assert list(loaded) == ["f.bin"]
    assert provenance.verify(loaded["f.bin"], tmp_path)
    (tmp_path / "f.bin").write_bytes(b"SYNTHETIC-2")  # tampered
    assert not provenance.verify(loaded["f.bin"], tmp_path)


def test_digest_is_order_independent() -> None:
    a, b = _entry("a", b"1"), _entry("b", b"2")
    assert provenance.digest([a, b]) == provenance.digest([b, a])
    assert provenance.digest([a]) != provenance.digest([a, b])
