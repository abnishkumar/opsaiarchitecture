# Module → file crosswalk

Quick lookup: where is each module 9–13 topic demonstrated in the repo?

## Module 9 — CI/CD & IaC

| Topic | Where |
|---|---|
| Git workflows & release mgmt | `.github/workflows/ci.yml`, `cd.yml`, `rollback.yml` |
| Secrets & env governance | `infra/secrets.tf`, `.env.example`, `app/config.py` |
| Terraform for AI infra | `infra/*.tf` (VPC, ECR, ECS, ALB, IAM, Secrets, multi-region) |
| Automated deploy & rollback | `scripts/deploy.sh`, `scripts/rollback.sh`, `infra/ecs.tf` (`deployment_circuit_breaker`) |
| API governance & policy enforcement | `app/governance/policies.py`, `policies.yaml` |

## Module 10 — Scaling, LB, Performance

| Topic | Where |
|---|---|
| HA architecture for LLMs | `infra/ecs.tf` (desired_count=2, multi-AZ), `infra/alb.tf` |
| L4/L7 load balancing | `infra/alb.tf` (ALB = L7); L4 concepts in ECS task networking |
| Prompt / embedding caching | `app/scaling/cache.py` (answer + prompt + embed TTLCaches) |
| Throttling, concurrency, queue | `app/governance/rate_limit.py`, `app/scaling/concurrency.py`, `app/scaling/queue.py` |
| Multi-region routing & failover | `app/scaling/router.py`, `infra/vpc.tf` (dual region), `infra/ecr.tf` (replication) |
| RAG performance optimisation | `app/rag/pipeline.py` + caches, batching in `embed_batch` |

## Module 11 — Security & Compliance

| Topic | Where |
|---|---|
| Prompt injection prevention | `app/security/prompt_guard.py` (direct + indirect) |
| Data governance for RAG | `app/security/pii.py`, policy `redact-pii-on-ingest` |
| Identity & access | `app/security/auth.py`, `infra/iam.tf` |
| Compliance requirements | `data/sample_docs/03_security_faq.md` (SOC2 narrative), policies enforce |
| Secure model hosting & net isolation | `infra/vpc.tf` (private subnets option), `infra/alb.tf` SGs, `infra/secrets.tf` |

## Module 12 — AI System Design

| Topic | Where |
|---|---|
| Enterprise copilot | `app/rag/pipeline.py` + Streamlit UI |
| Large scale retrieval | Pinecone via `app/rag/vectorstore.py` |
| Multi-agent (hook) | `app/scaling/queue.py` — worker pool = agents |
| Event-driven GenAI | queue + background workers |
| High volume platform | concurrency + queue + rate limit + cache |

## Module 13 — Project

The whole repo. `README.md` has the architecture diagram, `docs/runbook.md`
has the demo script, `tests/` proves it works.
