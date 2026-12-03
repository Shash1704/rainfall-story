"""Background jobs (location analysis outside the IMD grid needs a network fetch).

With Redis available, jobs go to the arq worker (`make worker`). Without Redis
they run in a local thread pool, so the app still works with one process.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from rainfall.api.cache import cache

log = logging.getLogger(__name__)

_pool = ThreadPoolExecutor(max_workers=2)
_local: dict[str, dict[str, Any]] = {}
_arq: Any = None


async def _arq_pool() -> Any:
    global _arq
    if _arq is None and cache.redis is not None:
        try:
            from arq import create_pool
            from arq.connections import RedisSettings

            _arq = await create_pool(RedisSettings.from_dsn(cache.url))
        except Exception as e:  # noqa: BLE001
            log.warning("arq unavailable (%s); using local pool", e)
    return _arq


def _run_location(lat: float, lon: float) -> dict[str, Any]:
    from rainfall.claims import location

    return location.build(lat, lon)


async def submit_location(lat: float, lon: float) -> str:
    key = f"loc-{lat:.3f}-{lon:.3f}"
    pool = await _arq_pool()
    if pool is not None:
        job = await pool.enqueue_job("location_job", lat, lon, _job_id=key + uuid.uuid4().hex[:6])
        if job is not None:
            return f"arq:{job.job_id}"
    jid = "local:" + uuid.uuid4().hex
    _local[jid] = {"status": "running"}
    loop = asyncio.get_running_loop()
    fut = loop.run_in_executor(_pool, _run_location, lat, lon)

    def done(f: asyncio.Future[dict[str, Any]]) -> None:
        exc = f.exception()
        if exc is not None:
            log.warning("location job failed: %s", exc)
            _local[jid] = {"status": "failed", "error": str(exc)}
        else:
            _local[jid] = {"status": "complete", "result": f.result()}

    fut.add_done_callback(done)
    return jid


async def status(jid: str) -> dict[str, Any] | None:
    if jid.startswith("local:"):
        return _local.get(jid)
    if jid.startswith("arq:"):
        from arq.jobs import Job, JobStatus

        pool = await _arq_pool()
        if pool is None:
            return None
        j = Job(jid[4:], pool)
        st = await j.status()
        if st == JobStatus.complete:
            info = await j.result_info()
            if info is None:
                return {"status": "failed", "error": "result expired"}
            if info.success:
                return {"status": "complete", "result": info.result}
            return {"status": "failed", "error": str(info.result)}
        if st == JobStatus.not_found:
            return None
        return {"status": "running"}
    return None
