"""Global async semaphore — caps how many LLM calls run at once.

Exposed so the demo can show what happens when concurrency > cap: the excess
requests block on the semaphore instead of hammering Gemini, and the queue
module picks them up.
"""
from __future__ import annotations

import asyncio

from app.config import get_settings

_settings = get_settings()

semaphore = asyncio.Semaphore(_settings.app_max_concurrency)
_in_flight = 0
_lock = asyncio.Lock()


async def acquire() -> None:
    global _in_flight
    await semaphore.acquire()
    async with _lock:
        _in_flight += 1


async def release() -> None:
    global _in_flight
    async with _lock:
        _in_flight = max(0, _in_flight - 1)
    semaphore.release()


def in_flight() -> int:
    return _in_flight


def capacity() -> int:
    return _settings.app_max_concurrency
