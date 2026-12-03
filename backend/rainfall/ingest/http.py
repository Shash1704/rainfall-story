"""Robust downloads: retries with backoff, atomic writes, size validation."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import requests

from rainfall import config


class DownloadError(RuntimeError):
    pass


class EmptyResponseError(DownloadError):
    """The server answered 200 with no content (data not published)."""


@dataclass(frozen=True)
class Downloaded:
    path: Path
    bytes: int
    sha256: str
    remote: dict[str, str]


def _session() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = config.USER_AGENT
    return s


def fetch(
    url: str,
    dest: Path,
    *,
    method: str = "GET",
    data: Mapping[str, str] | None = None,
    expected_bytes: int | Callable[[int], bool] | None = None,
    retries: int | None = None,
    timeout: float | None = None,
) -> Downloaded:
    """Download ``url`` to ``dest`` atomically (``dest.part`` then rename).

    ``expected_bytes`` is an exact size or a predicate on the size; a mismatch
    raises DownloadError and leaves no file behind. A 0-byte reply raises
    EmptyResponseError (several providers signal "not available" this way).
    """
    retries = config.HTTP_RETRIES if retries is None else retries
    timeout = config.HTTP_TIMEOUT_S if timeout is None else timeout
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        try:
            with _session().request(method, url, data=data, stream=True, timeout=timeout) as r:
                r.raise_for_status()
                h = hashlib.sha256()
                n = 0
                with part.open("wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                        h.update(chunk)
                        n += len(chunk)
                remote = {
                    k: r.headers[k]
                    for k in ("ETag", "Last-Modified", "Content-Length", "Content-Type")
                    if k in r.headers
                }
            if n == 0:
                part.unlink(missing_ok=True)
                raise EmptyResponseError(f"{url}: empty response")
            ok = (
                expected_bytes is None
                or (callable(expected_bytes) and expected_bytes(n))
                or (isinstance(expected_bytes, int) and n == expected_bytes)
            )
            if not ok:
                part.unlink(missing_ok=True)
                raise DownloadError(f"{url}: unexpected size {n} bytes (expected {expected_bytes})")
            part.replace(dest)
            return Downloaded(dest, n, h.hexdigest(), remote)
        except EmptyResponseError:
            raise
        except (requests.RequestException, DownloadError) as e:
            last_err = e
            part.unlink(missing_ok=True)
            if attempt < retries:
                ra = None
                if isinstance(e, requests.HTTPError) and e.response is not None:
                    ra = e.response.headers.get("Retry-After")
                time.sleep(_backoff(attempt, ra))
    raise DownloadError(f"{url}: failed after {retries + 1} attempts: {last_err}")


def _backoff(attempt: int, retry_after: str | None = None) -> float:
    if retry_after and retry_after.isdigit():
        return float(min(300.0, float(retry_after)))
    return float(min(120.0, 2.0 * 2**attempt))


def head(url: str, timeout: float = 60.0, retries: int | None = None) -> dict[str, str]:
    """HEAD with retries; honours Retry-After on 429/503."""
    retries = config.HTTP_RETRIES + 2 if retries is None else retries
    for attempt in range(retries + 1):
        try:
            r = _session().head(url, timeout=timeout, allow_redirects=True)
            if r.status_code in (429, 502, 503, 504) and attempt < retries:
                time.sleep(_backoff(attempt, r.headers.get("Retry-After")))
                continue
            r.raise_for_status()
            return {
                k: r.headers[k]
                for k in ("ETag", "Last-Modified", "Content-Length")
                if k in r.headers
            }
        except (requests.ConnectionError, requests.Timeout):
            if attempt >= retries:
                raise
            time.sleep(_backoff(attempt))
    raise DownloadError(f"{url}: HEAD failed after {retries + 1} attempts")


def list_directory(url: str, timeout: float = 60.0) -> list[str]:
    """File names linked from an Apache-style directory listing."""
    import re

    r = _session().get(url, timeout=timeout)
    r.raise_for_status()
    return [
        h for h in re.findall(r'href="([^"?/][^"]*)"', r.text) if not h.startswith(("http", "#"))
    ]
