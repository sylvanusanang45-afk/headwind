"""A tiny thread-safe TTL cache so we don't hammer free APIs with repeat lookups."""
from __future__ import annotations

import threading
import time
from typing import Any


class TTLCache:
    def __init__(self, ttl_s: float, max_items: int = 5000):
        self.ttl_s = ttl_s
        self.max_items = max_items
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any | None:
        now = time.monotonic()
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if hit[0] < now:
                del self._data[key]
                return None
            return hit[1]

    def set(self, key: Any, value: Any) -> None:
        with self._lock:
            if len(self._data) >= self.max_items:
                # Drop the oldest quarter; cheap and good enough for this workload.
                for k, _ in sorted(self._data.items(), key=lambda kv: kv[1][0])[: self.max_items // 4]:
                    del self._data[k]
            self._data[key] = (time.monotonic() + self.ttl_s, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()
