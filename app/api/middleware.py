"""FastAPI middleware: rate-limit + metrics wrapping.

Auth is a dependency (per-route), but throttling and metrics are cross-cutting
so they live here.
"""
from __future__ import annotations

import time

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.governance.rate_limit import RateLimiter
from app.observability import metrics

_limiter = RateLimiter(per_minute=get_settings().app_rate_limit_per_min)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Skip health and metrics so probes never get throttled.
        if request.url.path in ("/healthz", "/metrics"):
            return await call_next(request)
        key = request.headers.get("x-api-key", request.client.host if request.client else "anon")
        if not _limiter.allow(key):
            metrics.rate_limited.inc()
            return JSONResponse(
                status_code=429,
                content={"detail": "rate limit exceeded", "bucket": key},
            )
        return await call_next(request)


class TimingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        start = time.monotonic()
        response = await call_next(request)
        response.headers["x-response-time-ms"] = f"{(time.monotonic() - start) * 1000:.1f}"
        return response
