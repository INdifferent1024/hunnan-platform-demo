from __future__ import annotations

import json
import threading
import time
from typing import Any

from app.core.config import settings

try:  # Redis 可选：未配置或未安装时退化为进程内缓存，保证单机开箱即用
    import redis  # type: ignore
except Exception:  # pragma: no cover - 环境未安装 redis
    redis = None  # type: ignore


class Cache:
    def __init__(self) -> None:
        self._memory: dict[str, tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._redis = None
        if settings.REDIS_URL and redis is not None:
            try:
                self._redis = redis.Redis.from_url(
                    settings.REDIS_URL, decode_responses=True, socket_connect_timeout=1
                )
                self._redis.ping()
            except Exception:
                self._redis = None

    @property
    def backend(self) -> str:
        return "redis" if self._redis is not None else "memory"

    def get_json(self, key: str) -> Any | None:
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                return json.loads(raw) if raw else None
            except Exception:
                pass
        with self._lock:
            item = self._memory.get(key)
            if not item:
                return None
            expires_at, raw = item
            if expires_at < time.time():
                self._memory.pop(key, None)
                return None
            return json.loads(raw)

    def set_json(self, key: str, value: Any, ttl: int | None = None) -> None:
        ttl = ttl or settings.CACHE_TTL_SECONDS
        raw = json.dumps(value, ensure_ascii=False, default=str)
        if self._redis is not None:
            try:
                self._redis.setex(key, ttl, raw)
                return
            except Exception:
                pass
        with self._lock:
            self._memory[key] = (time.time() + ttl, raw)

    def delete(self, key: str) -> None:
        if self._redis is not None:
            try:
                self._redis.delete(key)
            except Exception:
                pass
        with self._lock:
            self._memory.pop(key, None)

    def delete_prefix(self, prefix: str) -> None:
        if self._redis is not None:
            try:
                for key in self._redis.scan_iter(match=f"{prefix}*"):
                    self._redis.delete(key)
            except Exception:
                pass
        with self._lock:
            for key in [k for k in self._memory if k.startswith(prefix)]:
                self._memory.pop(key, None)


cache = Cache()
