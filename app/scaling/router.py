"""Multi-region routing + failover.

The app is deployed to two AWS regions; each task also knows about a primary
and a secondary upstream LLM endpoint. This module:

    - picks a region based on a strategy (round-robin / primary-only / latency)
    - tracks per-region health and latency
    - automatically fails over to the secondary when the primary trips
    - exposes the state to /metrics for the classroom demo

Important: this doesn't actually change what Gemini endpoint we hit (Gemini
is a single global endpoint). It simulates the routing decision so students
can watch failover behaviour end-to-end.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Dict, List

from app.config import get_settings


@dataclass
class RegionHealth:
    name: str
    endpoint: str
    healthy: bool = True
    last_latency_ms: float = 0.0
    failures: int = 0
    successes: int = 0
    last_check: float = field(default_factory=time.time)


class Router:
    def __init__(self) -> None:
        s = get_settings()
        self.regions: Dict[str, RegionHealth] = {
            s.aws_region_primary: RegionHealth(name=s.aws_region_primary, endpoint=s.app_primary_endpoint),
            s.aws_region_secondary: RegionHealth(name=s.aws_region_secondary, endpoint=s.app_secondary_endpoint),
        }
        self._primary = s.aws_region_primary
        self._secondary = s.aws_region_secondary
        self.strategy = "failover"     # failover | round-robin
        self._rr_index = 0

    def pick(self) -> RegionHealth:
        if self.strategy == "round-robin":
            names: List[str] = list(self.regions.keys())
            for _ in range(len(names)):
                r = self.regions[names[self._rr_index % len(names)]]
                self._rr_index += 1
                if r.healthy:
                    return r
        # default: primary, fall through to secondary
        if self.regions[self._primary].healthy:
            return self.regions[self._primary]
        return self.regions[self._secondary]

    def record(self, region: str, *, ok: bool, latency_ms: float) -> None:
        r = self.regions.get(region)
        if not r:
            return
        r.last_latency_ms = latency_ms
        r.last_check = time.time()
        if ok:
            r.successes += 1
            r.failures = 0
            r.healthy = True
        else:
            r.failures += 1
            if r.failures >= 3:
                r.healthy = False

    def trip(self, region: str) -> None:
        """Force a region into unhealthy state — used by the /admin/fail endpoint."""
        if region in self.regions:
            self.regions[region].healthy = False
            self.regions[region].failures = 999

    def recover(self, region: str) -> None:
        if region in self.regions:
            r = self.regions[region]
            r.healthy = True
            r.failures = 0

    def snapshot(self) -> Dict[str, Dict]:
        return {
            k: {
                "endpoint": v.endpoint,
                "healthy": v.healthy,
                "last_latency_ms": v.last_latency_ms,
                "failures": v.failures,
                "successes": v.successes,
            }
            for k, v in self.regions.items()
        }


router = Router()


async def call_with_failover(fn, *args, **kwargs):
    """Wrap a blocking call so it's timed, recorded, and retried in the other region on failure."""
    s = get_settings()
    chosen = router.pick()
    start = time.monotonic()
    try:
        result = await asyncio.wait_for(
            asyncio.get_event_loop().run_in_executor(None, lambda: fn(*args, **kwargs)),
            timeout=s.app_failover_timeout_seconds,
        )
        router.record(chosen.name, ok=True, latency_ms=(time.monotonic() - start) * 1000)
        return result, chosen.name
    except Exception:                        # noqa: BLE001
        router.record(chosen.name, ok=False, latency_ms=(time.monotonic() - start) * 1000)
        # failover: force retry on the other region
        other = router.regions[router._secondary] if chosen.name == router._primary else router.regions[router._primary]
        start2 = time.monotonic()
        try:
            result = await asyncio.wait_for(
                asyncio.get_event_loop().run_in_executor(None, lambda: fn(*args, **kwargs)),
                timeout=s.app_failover_timeout_seconds,
            )
            router.record(other.name, ok=True, latency_ms=(time.monotonic() - start2) * 1000)
            return result, other.name
        except Exception as exc:             # noqa: BLE001
            router.record(other.name, ok=False, latency_ms=(time.monotonic() - start2) * 1000)
            raise RuntimeError(f"both regions failed: {exc}")
