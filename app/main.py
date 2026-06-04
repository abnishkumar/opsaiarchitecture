"""FastAPI entry point."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.middleware import RateLimitMiddleware, TimingMiddleware
from app.api.routes import router
from app.scaling.queue import job_queue


@asynccontextmanager
async def lifespan(_: FastAPI):
    await job_queue.start()
    yield
    await job_queue.stop()


app = FastAPI(
    title="GenAI Ops MVP",
    description="Classroom demo — RAG + full LLMOps envelope",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(TimingMiddleware)
app.add_middleware(RateLimitMiddleware)
app.include_router(router)
