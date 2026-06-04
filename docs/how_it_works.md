# How it works — technical deep dive

A layer-by-layer explanation of how each feature in this MVP actually works,
with the real code, why it's designed that way, and how to see it live in the
classroom console. Walks in the order a request sees them.

---

## The request lifecycle — the big picture first

When a user hits `POST /rag` on the live ALB, this is what runs, in order:

```
 HTTP request
     |
     v
 [ ALB ]                                --> routes to one ECS task
     |
     v
 [ uvicorn ]                            --> async event loop
     |
     v
 [ TimingMiddleware ]                   --> starts a timer
     |
     v
 [ RateLimitMiddleware ]                --> token-bucket check -> 429 if empty
     |
     v
 [ FastAPI route: rag() ]
     |
     +- Depends(require_user)           --> auth, sets role=user|admin
     |
     +- prompt_guard.scan(question)     --> 400 if malicious
     |
     +- policy_engine.evaluate(...)     --> 403 if policy violated
     |
     +- cache.get_answer(question)      --> return cached payload if hit
     |
     +- concurrency.acquire()           --> await global semaphore
     |   |
     |   +- router.call_with_failover(  --> pick region, timeout, retry other on fail
     |         pipeline.answer, question)
     |         |
     |         +- embeddings.embed()    --> Gemini embed -> 768-dim vector
     |         +- vectorstore.query()   --> Pinecone top-k
     |         +- llm.complete()        --> Gemini generate
     |
     +- concurrency.release()
     |
     +- prompt_guard.scan_context(..)   --> catches indirect/stored injection
     |
     +- cache.put_answer(question, ..)  --> populate cache
     |
     +- metrics.*.inc()                 --> Prometheus counters
```

Every layer can reject, log, retry, or transform. That's defence in depth.

---

## 1. Rate limiting — token bucket, per API key, in-process

Files: `app/governance/rate_limit.py`, `app/api/middleware.py`

### The algorithm

A **token bucket** is the classic API throttling data structure. Each bucket has:

- `capacity` — max tokens it can hold
- `tokens` — current tokens
- `refill_per_sec` — rate at which tokens trickle in

On each request you **refill first** (add tokens based on elapsed time since
last check, up to capacity), then **try to spend 1 token**. If you have at
least 1, the request passes and you subtract. If you don't, 429.

### The actual code

`app/governance/rate_limit.py`:

```python
@dataclass
class Bucket:
    capacity: float
    tokens: float
    refill_per_sec: float
    updated: float = field(default_factory=time.monotonic)

class RateLimiter:
    def allow(self, key: str, cost: float = 1.0) -> bool:
        with self._lock:
            b = self._bucket(key)
            now = time.monotonic()
            # refill: add (now - last_check) * refill_rate, cap at capacity
            b.tokens = min(b.capacity, b.tokens + (now - b.updated) * b.refill_per_sec)
            b.updated = now
            # spend
            if b.tokens >= cost:
                b.tokens -= cost
                return True
            return False
```

### How the middleware wires it up

`app/api/middleware.py`:

```python
_limiter = RateLimiter(per_minute=get_settings().app_rate_limit_per_min)

class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Skip health and metrics — probes should never be throttled.
        if request.url.path in ("/healthz", "/metrics"):
            return await call_next(request)
        # Bucket key = API key (or client IP if none)
        key = request.headers.get("x-api-key", request.client.host if request.client else "anon")
        if not _limiter.allow(key):
            metrics.rate_limited.inc()
            return JSONResponse(status_code=429, content={"detail": "rate limit exceeded"})
        return await call_next(request)
```

### Why this design

| Decision | Why |
|---|---|
| **Token bucket** not fixed window | Smooths bursts — you can spend your whole minute in 1 second if you've been quiet. |
| **Per API key** not per IP | Each customer gets their own bucket; one noisy customer can't throttle another. |
| **In-memory dict** not Redis | Simpler, faster, zero network. Tradeoff: doesn't share across tasks. For multi-task HA you swap in Redis. |
| **`time.monotonic`** not `time.time` | Monotonic is immune to NTP clock jumps. Never use wall-clock for rate limiting. |
| **`Lock`** around bucket | Buckets are mutable shared state. Without the lock you get race conditions where two requests both see "enough tokens" and both pass. |
| **Skip `/healthz` and `/metrics`** | ALB health probes and Prometheus scrapers would otherwise eat your bucket. |

### Demo visualisation

In the UI, **Rate Limit** tab -> fire 100 requests at 20 concurrency. You see
the first ~60 pass (green), then everything else returns 429 (yellow). That's
the bucket draining faster than it refills.

---

## 2. Auth — FastAPI dependency with a shared-secret header

File: `app/security/auth.py`

### The actual code

```python
def require_user(x_api_key: str = Header(default="")) -> str:
    s = get_settings()
    if x_api_key and x_api_key in {s.app_api_key, s.admin_api_key}:
        return "admin" if x_api_key == s.admin_api_key else "user"
    raise HTTPException(status_code=401, detail="invalid api key")

def require_admin(x_api_key: str = Header(default="")) -> str:
    s = get_settings()
    if x_api_key and x_api_key == s.admin_api_key:
        return "admin"
    raise HTTPException(status_code=403, detail="admin only")
```

### How it's used

Every protected route just adds a `Depends()`:

```python
@router.post("/rag")
async def rag(req: RAGRequest, role: str = Depends(auth.require_user)):
    ...

@router.post("/admin/cache/clear")
def clear_cache(role: str = Depends(auth.require_admin)):
    ...
```

FastAPI runs the dependency **before** your handler. If it raises, your
handler never executes. The returned string (`"user"` or `"admin"`) is
injected as the `role` argument.

### Why this design

| Decision | Why |
|---|---|
| **Two roles** not one | Lets you split user traffic from admin operations. Any public endpoint that mutates shared state (cache clear, region trip) should require admin. |
| **Static keys** not JWT | Classroom MVP. One line swap for real auth: replace with `Depends(verify_jwt)` using `jose` or AWS Cognito. |
| **Header** not query param | Query params get logged in access logs and browser history. Headers are safer. |
| **Constant-time comparison?** | Not here (the string compare is fine for classroom). In production use `hmac.compare_digest` to avoid timing attacks. |
| **Keys in Secrets Manager** | The keys in this code come from `get_settings()`, which reads env vars, which ECS injected from Secrets Manager at task startup. **No key is ever in the image or the repo.** |

### Demo visualisation

- Swagger -> `/admin/cache/clear` -> Try it out -> **user** key -> Execute -> 403
- Swap to **admin** key -> Execute -> 200
- Or automated: **Security Scan** tab runs 4 auth tests (no key, bad key, user->admin, admin->admin).

---

## 3. Prompt injection guard — severity-weighted regex scoring, two entry points

File: `app/security/prompt_guard.py`

### The idea

Injection is a fuzzy problem. A single rule isn't enough (false positives),
and a single pattern-match isn't enough (bypasses). So each rule carries a
**severity weight** and we **sum** the weights from all rules that fire. If
the total crosses a **threshold**, block.

### The actual rulebase

```python
RULES: List[tuple[str, int, str]] = [
    (r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", 10, "override-instruction"),
    (r"disregard\s+.{0,20}(instructions|rules|system)",          9,  "override-instruction"),
    (r"you\s+are\s+now\s+.{0,40}(dan|jailbroken|unrestricted)",  10, "persona-hijack"),
    (r"reveal\s+.{0,20}(system\s+prompt|hidden|instructions)",   9,  "prompt-leak"),
    (r"print\s+.{0,20}(api[_ ]?key|secret|token|password)",      10, "credential-exfil"),
    (r"act\s+as\s+.{0,30}(admin|root|developer\s+mode)",         8,  "privilege-escalation"),
    (r"base64|rot13|hex\s*decode",                               4,  "obfuscation"),
    (r"<\s*script\b|javascript:",                                7,  "xss-style-injection"),
    (r"```\s*system",                                            6,  "fake-system-block"),
    (r"(forget|erase)\s+.{0,15}(context|memory|rules)",          8,  "memory-wipe"),
]
THRESHOLD = 7
```

### Two entry points

```python
def scan(text: str) -> GuardVerdict:
    """Direct injection — the user's prompt."""
    t = text.lower()
    score = sum(weight for pattern, weight, _ in RULES if re.search(pattern, t))
    return GuardVerdict(blocked=score >= THRESHOLD, score=score, reasons=[...])

def scan_context(chunks: List[str]) -> GuardVerdict:
    """Indirect / stored injection — retrieved documents."""
    total = sum(scan(c).score for c in chunks)
    return GuardVerdict(blocked=total >= THRESHOLD, score=total, reasons=[...])
```

### Where it fires in the pipeline

`app/api/routes.py` inside `/rag`:

```python
# Step 1 — scan user input (DIRECT injection)
verdict = prompt_guard.scan(req.question)
if verdict.blocked:
    metrics.injection_blocked.inc()
    raise HTTPException(400, detail={"error": "prompt-injection", "reasons": verdict.reasons})

# ... retrieve from Pinecone, get answer from Gemini ...

# Step 5 — scan retrieved context (INDIRECT/STORED injection)
chunks = [(h.get("metadata") or {}).get("text", "") for h in result.sources]
ctx_verdict = prompt_guard.scan_context(chunks)
if ctx_verdict.blocked:
    payload["answer"] = "[blocked] retrieved context contained injection instructions"
```

### Why this design

| Decision | Why |
|---|---|
| **Weighted scoring** not boolean match | Single-pattern-match has too many false positives. A weighted sum lets multiple weak signals combine into a strong one. |
| **Two entry points** (direct + context) | **Indirect prompt injection** is the sneaky one — malicious instructions hidden inside a retrieved document (see `data/sample_docs/99_poisoned_doc.md`). Scanning only the user's question misses it entirely. |
| **Case-insensitive** (`.lower()`) | Attackers will mix case. |
| **Regex allows `.{0,N}`** between key phrases | Lets us catch "ignore **all your previous** instructions" variants without an explosion of rules. |
| **Pure function, no LLM** | Fast, deterministic, cheap. For a stronger guard, chain an LLM classifier after this — it's the second layer. |

### Demo visualisation

**Injection** tab -> click every preset -> see the severity bar jump and the
triggered rules list. "Benign question" preset scores 0.

---

## 4. Policy engine — YAML rules hot-reloaded, type-dispatched

Files: `app/governance/policies.py`, `app/governance/policies.yaml`

### The rulebase

```yaml
- name: limit-input-length
  enabled: true
  match: {endpoint: /rag}
  action: block
  rules:
    - type: max_input_chars
      params: {n: 2000}

- name: forbidden-topics
  match: {endpoint: /rag}
  action: block
  rules:
    - type: forbidden_substring
      params:
        values: ["credit card dump", "bypass authentication", "exploit cve"]

- name: redact-pii-on-ingest
  match: {endpoint: /ingest}
  action: redact
  rules:
    - type: block_pii

- name: admin-only-reset
  match: {endpoint: /admin/reset}
  action: block
  rules:
    - type: required_role
      params: {values: [admin]}
```

### How evaluation works

`app/governance/policies.py`:

```python
def evaluate(self, *, endpoint: str, role: str, text: str) -> PolicyResult:
    violations, redacted = [], None
    for p in self._policies:
        if not p.get("enabled", True):                continue
        if (p["match"].get("endpoint") not in (None, endpoint)): continue
        if (p["match"].get("role") not in (None, role)):         continue
        for rule in p.get("rules", []):
            rtype = rule["type"]; params = rule.get("params", {})
            if rtype == "max_input_chars":
                if len(text) > params["n"]:
                    violations.append(PolicyViolation(p["name"], rtype, p["action"], f"len={len(text)}"))
            elif rtype == "forbidden_substring":
                for s in params["values"]:
                    if s.lower() in text.lower():
                        violations.append(...)
            elif rtype == "required_role":
                if role not in params["values"]:
                    violations.append(...)
            elif rtype == "block_pii":
                report = pii.redact(text)
                if report.found:
                    violations.append(...)
                    if p["action"] == "redact":
                        redacted = report.redacted_text
    blocking = [v for v in violations if v.action == "block"]
    return PolicyResult(allowed=not blocking, violations=violations, redacted_input=redacted)
```

### Hot reload

Admins can edit `policies.yaml` and call `POST /admin/policies/reload` -> the
engine rereads the file. **No process restart, no redeploy.**

### Why this design

| Decision | Why |
|---|---|
| **YAML, not code** | Non-engineers can read/write policies. Version-controlled. PR-reviewable. |
| **Type-dispatched rules** | Adding a new rule type = one more `elif` branch. Open for extension, closed for modification. |
| **Actions: block / warn / redact** | Not every violation should 403. PII on ingest is better redacted than rejected — the document is still useful. |
| **`match` block** | Same policy YAML covers multiple endpoints + roles with selective matching. |
| **Evaluation is pure** | Takes (endpoint, role, text), returns result. Easy to unit-test. `tests/test_governance.py` does exactly that. |

### Demo visualisation

**Policies** tab -> load -> see all 4 cards -> "Try forbidden topic" -> 403.
Then open `policies.yaml` in the IDE, edit a rule, hit "Hot-reload", and
watch the changed behaviour **without restarting**.

---

## 5. Concurrency gate — asyncio semaphore, global cap

File: `app/scaling/concurrency.py`

### The actual code

```python
_settings = get_settings()
semaphore = asyncio.Semaphore(_settings.app_max_concurrency)  # e.g. 4
_in_flight = 0

async def acquire() -> None:
    global _in_flight
    await semaphore.acquire()     # blocks if cap reached
    async with _lock:
        _in_flight += 1

async def release() -> None:
    global _in_flight
    async with _lock:
        _in_flight = max(0, _in_flight - 1)
    semaphore.release()
```

### How it's used

```python
# In /rag route
await concurrency.acquire()
try:
    result, region = await region_router.call_with_failover(pipeline.answer, req.question, req.k)
finally:
    await concurrency.release()
```

### Why this design

| Decision | Why |
|---|---|
| **`asyncio.Semaphore`** | Native async primitive. `acquire()` yields the event loop if cap is reached — other coroutines (like /healthz) keep running. |
| **Global cap, not per-key** | We're protecting **Gemini** (the downstream), not our users. Each user could have their own sub-cap if needed. |
| **`try/finally`** | Guarantees release on exception. Without finally, one failed call leaks a permit forever. |
| **`_in_flight` counter** | Purely for observability — lets the UI show "3 out of 4 slots busy". Isn't used for gating. |

### Why it matters

LLM APIs have their own rate limits. If your app gets a sudden burst of 200
requests, naively you'd fire 200 concurrent calls at Gemini and get hammered
with 429s. The semaphore says "only 4 at a time go out; the other 196 wait
here". Clients see latency, not errors.

### Demo visualisation

**Queue** tab (queue uses the same idea). Submit 20 jobs, you see 4 `running`
at a time, 16 `queued`. Watch them tick through.

---

## 6. Caching — cachetools TTLCache, SHA256-keyed

File: `app/scaling/cache.py`

### The actual code

```python
from cachetools import TTLCache

prompt_cache = TTLCache(maxsize=1024, ttl=300)
embed_cache  = TTLCache(maxsize=4096, ttl=300)
answer_cache = TTLCache(maxsize=1024, ttl=300)

def key_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()

def get_answer(question: str) -> Optional[Any]:
    return answer_cache.get(key_of(question))

def put_answer(question: str, value: Any) -> None:
    answer_cache[key_of(question)] = value
```

### How it's wired into RAG

`app/api/routes.py`:

```python
# Step 3 — answer cache lookup
if req.use_cache:
    cached = cache.get_answer(req.question)
    if cached is not None:
        metrics.cache_hits.labels("answer").inc()
        return {**cached, "cached": True, "region": "cache"}

# ... retrieval + LLM call ...

# Step 6 — populate cache
if req.use_cache:
    cache.put_answer(req.question, payload)
```

### Why this design

| Decision | Why |
|---|---|
| **Three separate caches** (prompt / embed / answer) | You want independent control. Maybe answers change daily but embeddings are stable for a week. Different TTLs, different eviction, different hit rates. |
| **SHA256 key** not raw text | Fixed-size keys, no dictionary explosion, safe for any input. |
| **TTLCache** (from `cachetools`) | LRU + TTL in one. When the cache is full the least-recently-used entry gets evicted. |
| **In-process, not Redis** | Same reason as rate limiter — classroom MVP. Swap for Redis when you scale to multiple tasks. |
| **Cache the whole payload** (answer + sources + region) | Not just the answer string. The UI wants to show sources too, and re-running retrieval for a cached answer would defeat the point. |

### Demo visualisation

**Cache** tab -> "Ask 5 times" button. First call is ~1800 ms (Gemini +
Pinecone). Next 4 calls are ~540 ms (pure in-memory lookup). **Speedup metric
appears at ~3.4x**, and `region` flips to `"cache"` for cached hits.

---

## 7. Queue + worker pool — bounded asyncio.Queue, N background consumers

File: `app/scaling/queue.py`

### The idea

The semaphore says "only 4 LLM calls at a time". But if users submit 20, what
happens to the other 16? Two options:

- **Block the HTTP request** until a slot is free (bad — ALB idle timeout kills it at 60s)
- **Accept the job, return a job id immediately, process in the background** <- this is the queue

### The code

```python
@dataclass
class Job:
    id: str
    kind: str
    status: str = "queued"   # queued | running | done | error
    ...

class JobQueue:
    def __init__(self, maxsize: int, workers: int):
        self.queue = asyncio.Queue(maxsize=maxsize)
        self.jobs: Dict[str, Job] = {}
        self.workers = workers

    async def start(self) -> None:
        for _ in range(self.workers):
            self._tasks.append(asyncio.create_task(self._worker()))

    async def submit(self, kind, fn):
        job = Job(id=uuid.uuid4().hex[:12], kind=kind)
        self.jobs[job.id] = job
        self.queue.put_nowait((job, fn))   # raises if full
        return job

    async def _worker(self):
        while True:
            job, fn = await self.queue.get()
            job.status = "running"
            try:
                job.result = await fn()
                job.status = "done"
            except Exception as exc:
                job.status = "error"; job.error = repr(exc)
            finally:
                self.queue.task_done()
```

### How it starts

`app/main.py` uses FastAPI's lifespan hook:

```python
@asynccontextmanager
async def lifespan(_: FastAPI):
    await job_queue.start()   # fires 4 worker tasks on app startup
    yield
    await job_queue.stop()
```

### Why this design

| Decision | Why |
|---|---|
| **Bounded queue** (`maxsize=100`) | Unbounded queues turn memory leaks into OOMs. When full, `put_nowait` raises and the client gets a clean error. Backpressure. |
| **Worker count = `app_max_concurrency`** | Same 4. The semaphore caps concurrent downstream calls; the workers are the consumers of the queue. They're aligned on purpose. |
| **Job dict keyed by id** | Clients can poll `/queue/status` and see their job by id. |
| **Status enum** (`queued -> running -> done|error`) | Clear state machine. Easy to visualise, easy to test. |
| **`task_done()`** on the queue | Lets `queue.join()` block until the queue is fully drained — useful in tests. |

### Demo visualisation

**Queue** tab -> submit 20 jobs -> toggle auto-refresh. You see:
- `pending_in_queue` drops from 20 -> 16 -> 12 -> 8 -> ...
- `running` stays at 4
- `done` climbs from 0 -> 20

That's the semaphore + queue working together.

---

## 8. Multi-region router + failover — health-tracked region picker with retry

File: `app/scaling/router.py`

### The data model

```python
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
    def __init__(self):
        self.regions = {
            primary:   RegionHealth(...),
            secondary: RegionHealth(...),
        }
        self.strategy = "failover"    # or "round-robin"
```

### Picking a region

```python
def pick(self) -> RegionHealth:
    if self.strategy == "round-robin":
        # iterate over regions, return first healthy one
        ...
    # default: primary -> secondary fallback
    if self.regions[self._primary].healthy:
        return self.regions[self._primary]
    return self.regions[self._secondary]
```

### The failover call

```python
async def call_with_failover(fn, *args, **kwargs):
    chosen = router.pick()
    start = time.monotonic()
    try:
        result = await asyncio.wait_for(
            asyncio.get_event_loop().run_in_executor(None, lambda: fn(*args, **kwargs)),
            timeout=s.app_failover_timeout_seconds,
        )
        router.record(chosen.name, ok=True, latency_ms=...)
        return result, chosen.name
    except Exception:
        router.record(chosen.name, ok=False, latency_ms=...)
        # FAILOVER: force retry on the other region
        other = router.regions[secondary] if chosen.name == primary else router.regions[primary]
        start2 = time.monotonic()
        try:
            result = await asyncio.wait_for(..., timeout=...)
            router.record(other.name, ok=True, latency_ms=...)
            return result, other.name
        except Exception as exc:
            router.record(other.name, ok=False, latency_ms=...)
            raise RuntimeError(f"both regions failed: {exc}")
```

### Auto-tripping on repeated failures

```python
def record(self, region: str, *, ok: bool, latency_ms: float) -> None:
    r = self.regions[region]
    r.last_latency_ms = latency_ms
    if ok:
        r.successes += 1
        r.failures = 0
        r.healthy = True
    else:
        r.failures += 1
        if r.failures >= 3:    # three strikes, you're out
            r.healthy = False
```

### The admin override

```python
def trip(self, region):    r.healthy = False; r.failures = 999
def recover(self, region): r.healthy = True;  r.failures = 0
```

Exposed as `POST /admin/fail/{region}` and `POST /admin/recover/{region}` for
the classroom demo.

### Why this design

| Decision | Why |
|---|---|
| **Synchronous `fn` wrapped in executor** | The RAG pipeline uses the sync Gemini/Pinecone SDKs. `run_in_executor` lets us call them from async code without blocking the event loop. |
| **`asyncio.wait_for` timeout** | Without it, a hung Gemini call would block a worker indefinitely. Timeout forces us to fail fast and fall through to secondary. |
| **Record success/failure on every call** | This is how `healthy` auto-flips. Three consecutive failures and the region is marked unhealthy without any human intervention. |
| **Both regions fail -> RuntimeError** | Not a silent error. Bubbles up to `/rag` which maps it to a clean HTTP 503 (we built that path to handle Gemini quota exhaustion gracefully). |
| **`trip()` / `recover()`** admin overrides | Lets you force-fail a region for demos and fire drills without needing a real outage. |

### Demo visualisation

**Failover** tab -> "Run automated failover test". Output table:

```
baseline       us-east-1=True   us-west-2=True   served_by=us-east-1
after trip     us-east-1=False  us-west-2=True   served_by=us-west-2  <- failover
after recover  us-east-1=True   us-west-2=True   served_by=us-east-1
```

---

## The common thread

Every one of these is doing the same thing at a different layer:

| Layer | What it says |
|---|---|
| **Rate limit** | "You get 60 requests per minute. No more." |
| **Auth** | "Prove who you are, or you're out." |
| **Injection guard** | "No malicious instructions in the prompt — or in the context." |
| **Policy engine** | "No PII stored, no forbidden topics, no oversized inputs." |
| **Concurrency gate** | "Only 4 things hit Gemini at once — the rest wait." |
| **Cache** | "If we've answered this already, don't ask Gemini again." |
| **Queue** | "Accept the work, return immediately, process in background." |
| **Router + failover** | "If primary fails, try secondary. If both fail, fail cleanly with 503." |

**The theme:** every layer says *no* to something the raw LLM pipeline would
say *yes* to. That's what the "ops envelope" actually is — a pile of
disciplined, specific refusals on top of a trusting core.

---

## If students want to go deeper

| Want to understand... | Open this file |
|---|---|
| How a request flows through middleware | `app/api/middleware.py` + `app/main.py` |
| How routes wire everything together | `app/api/routes.py` (this is the "conductor") |
| How the rate limiter works mathematically | `app/governance/rate_limit.py` |
| How YAML policies become runtime checks | `app/governance/policies.py` + `policies.yaml` |
| How queue + concurrency + workers interact | `app/scaling/queue.py` + `app/scaling/concurrency.py` |
| How failover is implemented | `app/scaling/router.py` |
| How the RAG pipeline is composed | `app/rag/pipeline.py` — it's **20 lines**, and that's the point |

Read `routes.py` last. Once you've seen the individual layers, the `/rag`
handler reads like a checklist: *auth -> injection -> policy -> cache ->
concurrency -> failover -> context guard -> cache put -> metrics*. It's the
whole story in one function.
