"""Per-client token-bucket rate limiter (throttling demo).

In-process only — for a real deployment swap the bucket store for Redis so
all ECS tasks share it. The interface stays the same.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from threading import Lock
from typing import Dict


@dataclass
class Bucket:
    capacity: float
    tokens: float
    refill_per_sec: float
    updated: float = field(default_factory=time.monotonic)


class RateLimiter:
    def __init__(self, per_minute: int):
        self.per_minute = per_minute
        self._buckets: Dict[str, Bucket] = {}
        self._lock = Lock()

    def _bucket(self, key: str) -> Bucket:
        if key not in self._buckets:
            self._buckets[key] = Bucket(
                capacity=float(self.per_minute),
                tokens=float(self.per_minute),
                refill_per_sec=self.per_minute / 60.0,
            )
        return self._buckets[key]

    def allow(self, key: str, cost: float = 1.0) -> bool:
        with self._lock:
            b = self._bucket(key)
            now = time.monotonic()
            b.tokens = min(b.capacity, b.tokens + (now - b.updated) * b.refill_per_sec)
            b.updated = now
            if b.tokens >= cost:
                b.tokens -= cost
                return True
            return False

    def snapshot(self) -> Dict[str, float]:
        with self._lock:
            return {k: round(v.tokens, 2) for k, v in self._buckets.items()}
