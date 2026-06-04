"""HTTP routes — thin controllers that wire the building blocks together.

Every feature from modules 9–13 has an endpoint that can be exercised
independently, so the Streamlit UI (and pytest) can demo each one in isolation
or as an end-to-end flow.
"""
from __future__ import annotations

import asyncio
from dataclasses import asdict
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.governance import policies
from app.observability import metrics
from app.rag import ingest, pipeline
from app.scaling import cache, concurrency, router as region_router
from app.scaling.queue import job_queue
from app.security import auth, pii, prompt_guard

router = APIRouter()


# ---------- schemas ----------
class RAGRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    k: int = 4
    use_cache: bool = True


class IngestRequest(BaseModel):
    source: str
    text: str


class SubmitJobRequest(BaseModel):
    question: str
    count: int = 1


# ---------- health / meta ----------
_LANDING_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>GenAI Ops MVP</title>
<style>
body{font-family:system-ui,sans-serif;max-width:780px;margin:40px auto;padding:0 20px;color:#222;line-height:1.55}
h1{margin-bottom:4px}code,pre{background:#f4f4f6;padding:2px 6px;border-radius:4px;font-size:14px}
pre{padding:12px;overflow-x:auto}a{color:#0a66ff;text-decoration:none}a:hover{text-decoration:underline}
.tag{display:inline-block;background:#0a66ff;color:#fff;padding:2px 8px;border-radius:4px;font-size:12px}
</style></head><body>
<h1>GenAI Ops MVP <span class="tag">live</span></h1>
<p>Classroom RAG application demonstrating modules 9-13 of the LLMOps curriculum.</p>

<h2>Try it</h2>
<ul>
  <li><a href="/docs"><b>Interactive API docs (Swagger UI)</b></a> &mdash; click <em>Authorize</em>, paste your <code>x-api-key</code>, then run any endpoint</li>
  <li><a href="/healthz">/healthz</a> &mdash; liveness probe</li>
  <li><a href="/metrics">/metrics</a> &mdash; Prometheus metrics</li>
  <li><a href="/redoc">/redoc</a> &mdash; alternative API docs</li>
</ul>

<h2>Quick test (curl)</h2>
<pre>curl -X POST $URL/ingest \\
  -H "x-api-key: &lt;APP_API_KEY&gt;" \\
  -H "content-type: application/json" \\
  -d '{"source":"sla.md","text":"Acme SLA: 99.9 percent uptime."}'

curl -X POST $URL/rag \\
  -H "x-api-key: &lt;APP_API_KEY&gt;" \\
  -H "content-type: application/json" \\
  -d '{"question":"what is the SLA?"}'</pre>

<h2>Streamlit console</h2>
<p>For a tab-per-feature classroom demo, run locally:</p>
<pre>export API_BASE_URL="http://&lt;this-host&gt;"
export APP_API_KEY="..."
export ADMIN_API_KEY="..."
streamlit run ui/streamlit_app.py</pre>
</body></html>
"""


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def landing() -> HTMLResponse:
    return HTMLResponse(_LANDING_HTML)


@router.get("/healthz")
def healthz() -> Dict[str, str]:
    return {"status": "ok"}


@router.get("/metrics")
def metrics_endpoint() -> Response:
    return Response(content=metrics.render(), media_type="text/plain; version=0.0.4")


@router.get("/config")
def config_view(role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    s = get_settings()
    return {
        "env": s.app_env,
        "role": role,
        "max_concurrency": s.app_max_concurrency,
        "rate_limit_per_min": s.app_rate_limit_per_min,
        "cache_ttl_seconds": s.app_cache_ttl_seconds,
        "primary_region": s.aws_region_primary,
        "secondary_region": s.aws_region_secondary,
    }


# ---------- RAG ----------
@router.post("/rag")
async def rag(req: RAGRequest, role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    # 1. input prompt-injection guard
    verdict = prompt_guard.scan(req.question)
    if verdict.blocked:
        metrics.injection_blocked.inc()
        metrics.rag_requests.labels("blocked").inc()
        raise HTTPException(400, detail={"error": "prompt-injection", "reasons": verdict.reasons})

    # 2. policy engine
    presult = policies.engine().evaluate(endpoint="/rag", role=role, text=req.question)
    if not presult.allowed:
        for v in presult.violations:
            metrics.policy_blocked.labels(v.policy).inc()
        metrics.rag_requests.labels("blocked").inc()
        raise HTTPException(403, detail={"error": "policy-violation", "violations": [asdict(v) for v in presult.violations]})

    # 3. answer cache
    if req.use_cache:
        cached = cache.get_answer(req.question)
        if cached is not None:
            metrics.cache_hits.labels("answer").inc()
            metrics.rag_requests.labels("cache").inc()
            return {**cached, "cached": True, "region": "cache"}

    # 4. concurrency gate + multi-region call with failover
    await concurrency.acquire()
    try:
        with metrics.rag_latency.time():
            result, region = await region_router.call_with_failover(pipeline.answer, req.question, req.k)
    except RuntimeError as exc:
        # Both regions failed — surface as 503 (upstream unavailable),
        # not 500. Common cause: Gemini demand spike returning UNAVAILABLE.
        metrics.rag_requests.labels("upstream-error").inc()
        raise HTTPException(status_code=503, detail={"error": "upstream-unavailable", "message": str(exc)})
    finally:
        await concurrency.release()

    # 5. context-level injection guard (indirect / stored)
    chunks = [(h.get("metadata") or {}).get("text", "") for h in result.sources]
    ctx_verdict = prompt_guard.scan_context(chunks)
    payload: Dict[str, Any] = {
        "answer": result.answer,
        "sources": result.sources,
        "region": region,
        "context_guard": {"blocked": ctx_verdict.blocked, "score": ctx_verdict.score, "reasons": ctx_verdict.reasons},
    }
    if ctx_verdict.blocked:
        metrics.injection_blocked.inc()
        payload["answer"] = "[blocked] retrieved context contained injection instructions"

    if req.use_cache:
        cache.put_answer(req.question, payload)
    metrics.rag_requests.labels("ok").inc()
    return payload


# ---------- ingest ----------
@router.post("/ingest")
def ingest_doc(req: IngestRequest, role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    presult = policies.engine().evaluate(endpoint="/ingest", role=role, text=req.text)
    if not presult.allowed:
        raise HTTPException(403, detail={"error": "policy-violation", "violations": [asdict(v) for v in presult.violations]})
    text_to_use = presult.redacted_input or req.text
    n = ingest.ingest_text(source=req.source, text=text_to_use)
    return {"ingested_chunks": n, "redacted": presult.redacted_input is not None}


# ---------- pii / security demos ----------
@router.post("/security/pii")
def pii_scan(text: str, role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    report = pii.redact(text)
    return {"found": report.found, "redacted": report.redacted_text}


@router.post("/security/injection")
def injection_scan(text: str, role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    v = prompt_guard.scan(text)
    return {"blocked": v.blocked, "score": v.score, "reasons": v.reasons}


# ---------- governance / admin ----------
@router.get("/governance/policies")
def get_policies(role: str = Depends(auth.require_user)) -> List[Dict[str, Any]]:
    return policies.engine().policies


@router.post("/admin/policies/reload")
def reload_policies(role: str = Depends(auth.require_admin)) -> Dict[str, str]:
    policies.engine().reload()
    return {"status": "reloaded"}


@router.post("/admin/cache/clear")
def clear_cache(role: str = Depends(auth.require_admin)) -> Dict[str, str]:
    cache.clear_all()
    return {"status": "cleared"}


@router.get("/admin/cache/stats")
def cache_stats(role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    return cache.stats()


@router.post("/admin/fail/{region}")
def trip_region(region: str, role: str = Depends(auth.require_admin)) -> Dict[str, Any]:
    region_router.router.trip(region)
    return region_router.router.snapshot()


@router.post("/admin/recover/{region}")
def recover_region(region: str, role: str = Depends(auth.require_admin)) -> Dict[str, Any]:
    region_router.router.recover(region)
    return region_router.router.snapshot()


@router.get("/admin/regions")
def regions(role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    snap = region_router.router.snapshot()
    for name, info in snap.items():
        metrics.region_health.labels(name).set(1.0 if info["healthy"] else 0.0)
    return snap


# ---------- queue / concurrency demo ----------
@router.post("/queue/submit")
async def queue_submit(req: SubmitJobRequest, role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    await job_queue.start()
    jobs = []
    for _ in range(max(1, req.count)):
        async def _run(q=req.question):
            await asyncio.sleep(0.2)   # simulate LLM latency
            return pipeline.answer(q).answer
        job = await job_queue.submit("rag", _run)
        jobs.append(job.id)
    metrics.queue_depth.set(job_queue.queue.qsize())
    return {"submitted": jobs, "stats": job_queue.stats()}


@router.get("/queue/status")
def queue_status(role: str = Depends(auth.require_user)) -> Dict[str, Any]:
    metrics.queue_depth.set(job_queue.queue.qsize())
    return {
        "queue": job_queue.stats(),
        "concurrency": {"in_flight": concurrency.in_flight(), "capacity": concurrency.capacity()},
        "jobs": {
            jid: {"status": j.status, "error": j.error, "kind": j.kind}
            for jid, j in list(job_queue.jobs.items())[-50:]
        },
    }
