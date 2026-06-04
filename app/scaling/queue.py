"""Bounded async job queue with background worker pool.

This is the 'queue management' demo: submit N jobs, watch only `max_concurrency`
of them run in parallel, the rest wait in the queue. Full stats exposed to
/metrics and the UI.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, Optional

from app.config import get_settings

_settings = get_settings()


@dataclass
class Job:
    id: str
    kind: str
    status: str = "queued"             # queued | running | done | error
    submitted_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    result: Any = None
    error: Optional[str] = None


class JobQueue:
    def __init__(self, maxsize: int, workers: int):
        self.queue: asyncio.Queue[tuple[Job, Callable[[], Awaitable[Any]]]] = asyncio.Queue(maxsize=maxsize)
        self.jobs: Dict[str, Job] = {}
        self.workers = workers
        self._tasks: list[asyncio.Task] = []
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        for _ in range(self.workers):
            self._tasks.append(asyncio.create_task(self._worker()))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()

    async def submit(self, kind: str, fn: Callable[[], Awaitable[Any]]) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], kind=kind)
        self.jobs[job.id] = job
        try:
            self.queue.put_nowait((job, fn))
        except asyncio.QueueFull:
            job.status = "error"
            job.error = "queue-full"
            raise
        return job

    async def _worker(self) -> None:
        while True:
            job, fn = await self.queue.get()
            job.status = "running"
            job.started_at = time.time()
            try:
                job.result = await fn()
                job.status = "done"
            except Exception as exc:           # noqa: BLE001
                job.status = "error"
                job.error = repr(exc)
            finally:
                job.finished_at = time.time()
                self.queue.task_done()

    def stats(self) -> Dict[str, Any]:
        counts = {"queued": 0, "running": 0, "done": 0, "error": 0}
        for j in self.jobs.values():
            counts[j.status] = counts.get(j.status, 0) + 1
        return {
            "pending_in_queue": self.queue.qsize(),
            "workers": self.workers,
            "maxsize": self.queue.maxsize,
            "counts": counts,
        }


job_queue = JobQueue(
    maxsize=_settings.app_queue_maxsize,
    workers=_settings.app_max_concurrency,
)
