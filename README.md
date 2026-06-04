# GenAI Ops MVP — Classroom Edition

A **small but complete** RAG application that demonstrates every topic from Modules 9–13:
CI/CD, IaC (Terraform), scaling (throttling / concurrency / queue / multi-region / failover / cache),
security (prompt injection / PII / auth / governance), observability, and multi-agent design.

The **core app is intentionally tiny** — a RAG endpoint using **Gemini embeddings + Gemini 2.5 LLM + Pinecone**.
Everything else is the LLMOps/infra envelope around it, built so each feature can be demoed live from a
Streamlit UI and verified with pytest.

---

## 1. Architecture at a glance

```
            ┌─────────────────┐
            │  Streamlit UI   │  (ui/streamlit_app.py)  <-- demo console
            └────────┬────────┘
                     │ HTTPS
                     ▼
            ┌─────────────────┐
   AWS ALB  │   FastAPI app   │  (app/main.py)
            │                 │
            │  middleware:    │   - auth
            │                 │   - rate limit (throttle)
            │                 │   - prompt-injection guard
            │                 │   - PII redaction
            │                 │   - policy engine
            │                 │   - concurrency semaphore
            │                 │   - prompt/embedding cache
            │                 │   - queue + worker
            │                 │   - multi-region router + failover
            │                 │   - metrics
            └────────┬────────┘
                     │
        ┌────────────┼─────────────┐
        ▼            ▼             ▼
   Gemini API   Pinecone       CloudWatch
   (embed+LLM)  (vectors)      (logs/metrics)
```

Deployed on **AWS ECS Fargate** in **two regions** (us-east-1 + us-west-2), fronted by an ALB.
Images live in **ECR**. All secrets in **AWS Secrets Manager**. Provisioned by **Terraform**.
Shipped via **GitHub Actions** (plan → apply → deploy → smoke → rollback).

## 2. Repo layout

```
app/            FastAPI application (RAG + all LLMOps features)
ui/             Streamlit classroom console
infra/          Terraform (VPC, ECR, ECS, ALB, IAM, Secrets, multi-region)
.github/        CI/CD workflows
scripts/        Bootstrap, deploy, rollback, local-run scripts
tests/          Pytest suite — every feature has a test
data/           Sample documents (incl. a prompt-injection attack doc)
```

## 3. Required API keys / secrets

Put these in `.env` (copy from `.env.example`):

| Key | Purpose |
|---|---|
| `GEMINI_API_KEY` | Google AI Studio — for embeddings + LLM |
| `PINECONE_API_KEY` | Pinecone vector DB |
| `PINECONE_INDEX` | Index name (auto-created) |
| `AWS_ACCESS_KEY_ID` | AWS deploy credentials |
| `AWS_SECRET_ACCESS_KEY` | AWS deploy credentials |
| `AWS_REGION_PRIMARY` | e.g. `us-east-1` |
| `AWS_REGION_SECONDARY` | e.g. `us-west-2` |
| `APP_API_KEY` | Static API key for the FastAPI app (demo auth) |
| `ADMIN_API_KEY` | Admin key for governance endpoints |

## 4. Quick start (local)

```bash
python -m venv .venv && source .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # fill in values
python scripts/ingest_local.py  # loads data/sample_docs into Pinecone
uvicorn app.main:app --reload   # http://localhost:8000/docs
streamlit run ui/streamlit_app.py
```

Run the full test suite:

```bash
pytest -v
```

## 5. Deploy to AWS (autonomous)

```bash
bash scripts/bootstrap.sh        # creates tfstate bucket + DynamoDB lock
bash scripts/deploy.sh           # terraform apply + docker build/push + ECS update
```

Or push to `main` — GitHub Actions does the same via `.github/workflows/cd.yml`.

## 6. What each module maps to

See `docs/module_map.md` for the topic → file crosswalk, and `docs/runbook.md`
for the classroom demo script (step-by-step: what to click and what to expect).
