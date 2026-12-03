"""arq worker: `arq rainfall.api.worker.WorkerSettings` (or `make worker`)."""

from __future__ import annotations

import os
from typing import Any

from arq.connections import RedisSettings


async def location_job(ctx: dict[str, Any], lat: float, lon: float) -> dict[str, Any]:
    from rainfall.claims import location

    return location.build(lat, lon)


class WorkerSettings:
    functions = [location_job]
    redis_settings = RedisSettings.from_dsn(os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    job_timeout = 600
    keep_result = 3600
