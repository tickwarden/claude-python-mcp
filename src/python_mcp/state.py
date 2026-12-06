"""Session state persistence: in-memory or Redis/DB."""

from __future__ import annotations

import json
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from .config import settings

logger = logging.getLogger(__name__)


class StateStore(ABC):
    @abstractmethod
    async def get(self, key: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def set(self, key: str, value: dict[str, Any], ttl: int | None = None) -> None: ...

    @abstractmethod
    async def delete(self, key: str) -> None: ...

    @abstractmethod
    async def keys(self, pattern: str = "*") -> list[str]: ...


class MemoryStateStore(StateStore):
    def __init__(self) -> None:
        self._data: dict[str, tuple[dict[str, Any], float | None]] = {}

    def _purge(self) -> None:
        now = time.time()
        expired = [k for k, (_, exp) in self._data.items() if exp is not None and exp < now]
        for k in expired:
            self._data.pop(k, None)

    async def get(self, key: str) -> dict[str, Any] | None:
        self._purge()
        item = self._data.get(key)
        if item is None:
            return None
        value, exp = item
        if exp is not None and exp < time.time():
            self._data.pop(key, None)
            return None
        return dict(value)

    async def set(self, key: str, value: dict[str, Any], ttl: int | None = None) -> None:
        exp = (time.time() + ttl) if ttl else None
        self._data[key] = (dict(value), exp)

    async def delete(self, key: str) -> None:
        self._data.pop(key, None)

    async def keys(self, pattern: str = "*") -> list[str]:
        self._purge()
        if pattern == "*":
            return list(self._data.keys())
        if pattern.endswith("*"):
            prefix = pattern[:-1]
            return [k for k in self._data if k.startswith(prefix)]
        return [k for k in self._data if k == pattern]


class RedisStateStore(StateStore):
    def __init__(self, url: str) -> None:
        try:
            import redis.asyncio as redis  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "redis package required for SESSION_STORE=redis. Install with: pip install redis"
            ) from e
        self._redis = redis.from_url(url, decode_responses=True)

    async def get(self, key: str) -> dict[str, Any] | None:
        raw = await self._redis.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    async def set(self, key: str, value: dict[str, Any], ttl: int | None = None) -> None:
        payload = json.dumps(value, default=str)
        if ttl:
            await self._redis.setex(key, ttl, payload)
        else:
            await self._redis.set(key, payload)

    async def delete(self, key: str) -> None:
        await self._redis.delete(key)

    async def keys(self, pattern: str = "*") -> list[str]:
        return [k async for k in self._redis.scan_iter(match=pattern)]


def create_state_store() -> StateStore:
    backend = (settings.session_store or "memory").lower()
    if backend == "redis":
        try:
            store = RedisStateStore(settings.redis_url)
            logger.info("Session state store: Redis (%s)", settings.redis_url)
            return store
        except Exception as e:
            logger.warning("Redis unavailable (%s), falling back to memory", e)
    logger.info("Session state store: memory")
    return MemoryStateStore()


_state_store: StateStore | None = None


def get_state_store() -> StateStore:
    global _state_store
    if _state_store is None:
        _state_store = create_state_store()
    return _state_store
