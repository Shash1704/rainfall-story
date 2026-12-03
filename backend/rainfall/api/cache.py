"""Response cache: Redis when reachable, else an in-process TTL cache.

Keys are sha256(route + sorted query + data_version), so a new precompute
invalidates everything automatically. The cache never stores errors.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from typing import Any

log = logging.getLogger(__name__)

aioredis: Any
try:
    import redis.asyncio as aioredis
except ImportError:  # pragma: no cover
    aioredis = None


class Cache:
    def __init__(self) -> None:
        self.url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
        self._r: Any = None
        self._mem: dict[str, tuple[float, bytes]] = {}
        self.backend = "memory"

    async def connect(self) -> None:
        if aioredis is None:
            return
        try:
            r = aioredis.from_url(self.url, socket_connect_timeout=0.5)
            await r.ping()
            self._r, self.backend = r, "redis"
        except Exception as e:  # noqa: BLE001
            log.warning("Redis unavailable (%s); using in-process cache", e)

    @staticmethod
    def key(route: str, params: dict[str, Any], version: str) -> str:
        raw = json.dumps([route, sorted(params.items()), version], default=str)
        return "rs:" + hashlib.sha256(raw.encode()).hexdigest()

    async def get(self, k: str) -> bytes | None:
        if self._r is not None:
            try:
                v = await self._r.get(k)
                return bytes(v) if v is not None else None
            except Exception:  # noqa: BLE001
                return None
        hit = self._mem.get(k)
        if hit and hit[0] > time.time():
            return hit[1]
        return None

    async def set(self, k: str, v: bytes, ttl: int = 86400) -> None:
        if self._r is not None:
            try:
                await self._r.set(k, v, ex=ttl)
                return
            except Exception:  # noqa: BLE001
                pass
        if len(self._mem) > 2000:
            self._mem.clear()
        self._mem[k] = (time.time() + ttl, v)

    @property
    def redis(self) -> Any:
        return self._r


cache = Cache()
