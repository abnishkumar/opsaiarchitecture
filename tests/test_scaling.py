import asyncio

import pytest

from app.scaling import cache
from app.scaling.queue import JobQueue
from app.scaling.router import Router


def test_cache_roundtrip():
    cache.clear_all()
    cache.put_answer("q", {"answer": "a"})
    assert cache.get_answer("q") == {"answer": "a"}


@pytest.mark.asyncio
async def test_queue_runs_jobs():
    q = JobQueue(maxsize=10, workers=2)
    await q.start()
    results = []

    async def job():
        await asyncio.sleep(0.01)
        results.append(1)
        return "ok"

    for _ in range(5):
        await q.submit("test", job)
    await q.queue.join()
    assert len(results) == 5
    assert q.stats()["counts"]["done"] == 5
    await q.stop()


def test_router_failover_to_secondary():
    r = Router()
    primary = r._primary
    secondary = r._secondary
    r.trip(primary)
    picked = r.pick()
    assert picked.name == secondary
    r.recover(primary)
    assert r.pick().name == primary
