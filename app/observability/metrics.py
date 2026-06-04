"""Prometheus metrics — exposed at /metrics."""
from __future__ import annotations

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest

REGISTRY = CollectorRegistry()

rag_requests = Counter(
    "rag_requests_total", "RAG requests", ["status"], registry=REGISTRY
)
rag_latency = Histogram(
    "rag_latency_seconds", "RAG end-to-end latency", registry=REGISTRY
)
cache_hits = Counter(
    "cache_hits_total", "Answer cache hits", ["cache"], registry=REGISTRY
)
rate_limited = Counter(
    "rate_limited_total", "Rate-limited requests", registry=REGISTRY
)
policy_blocked = Counter(
    "policy_blocked_total", "Requests blocked by a policy", ["policy"], registry=REGISTRY
)
injection_blocked = Counter(
    "injection_blocked_total", "Requests blocked by prompt guard", registry=REGISTRY
)
queue_depth = Gauge(
    "queue_depth", "Background queue depth", registry=REGISTRY
)
region_health = Gauge(
    "region_health", "1 if healthy, 0 otherwise", ["region"], registry=REGISTRY
)


def render() -> bytes:
    return generate_latest(REGISTRY)
