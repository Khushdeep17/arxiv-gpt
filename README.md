# arXiv-GPT

[![CI Pipeline](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml/badge.svg)](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.112.0-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React 18](https://img.shields.io/badge/React-18.2.0-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)](https://redis.io)
[![Tests](https://img.shields.io/badge/Tests-322_Passed-brightgreen)](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml)

**arXiv-GPT** is an async full-stack AI research assistant that turns queries into 6-field paper summaries, cross-document syntheses, and PDF briefings — streamed via SSE and backed by PostgreSQL, Redis, Argon2id/JWT + Google OAuth2, and AWS S3.

**Live Demo:** [https://arxiv-gpt.onrender.com/](https://arxiv-gpt.onrender.com/)

---

## System Flow

```mermaid
flowchart LR
    UI["React 18 SPA<br/>(Search • SSE • Bookmarks)"] -->|REST + SSE| API["FastAPI Gateway<br/>(Redis Limiter • Argon2id/JWT)"]
    API -->|202 Ticket| Jobs["JobService (asyncio)"]
    Jobs --> Graph["ResearchGraph<br/>Plan → Fetch → Critic → Gather → Synthesize → Export"]
    Graph -->|qwen3.8-27b • gpt-oss-120b| Groq["Groq API"]
    Graph -->|Papers & PDFs| Arxiv["arXiv API"]
    Graph -->|Cache & History| DB[("PostgreSQL")]
    Graph -->|PDFs| S3[("AWS S3")]
    API <-->|Limits • Blacklist • Cache| Redis[("Redis")]
```

`POST /api/v1/research/jobs` queues a background `ResearchGraph` task (`202 Accepted`) and streams progress (`PLANNING → FETCHING → EVALUATING → SUMMARIZING → SYNTHESIZING → COMPLETE`) over SSE. `qwen/qwen3.8-27b` plans and self-corrects arXiv queries; `openai/gpt-oss-120b` concurrently extracts 6-field Pydantic V2 summaries, on-demand full-PDF Deep Dives (`pypdf`), and cross-paper syntheses cached in PostgreSQL & Redis.

---

## Tech Stack

| Layer | Stack |
| :--- | :--- |
| **Frontend** | React 18, Tailwind CSS, React Router, Axios |
| **Backend** | Python 3.10, FastAPI, Uvicorn, Pydantic v2, httpx |
| **AI & PDFs** | Groq SDK (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`), `arxiv`, `tenacity`, `pypdf`, `reportlab` |
| **Data & Cache** | PostgreSQL 16 (Neon), SQLAlchemy 2.0, `psycopg` v3, Alembic, Redis 7 (Upstash), AWS S3 (`boto3`) |
| **Auth & CI/CD** | `argon2-cffi`, `PyJWT`, Google OAuth2, Resend, `unittest`/`pytest`, Jest, GitHub Actions, Docker |

---

## Benchmarks

Full reports & charts: [AI Evaluation](evaluation_v2/AI_EVALUATION_REPORT.md) · [SDE Systems Evaluation](evaluation_v2/SDE_EVALUATION_REPORT.md)

| Category | Metric | Measured Result |
| :--- | :--- | :--- |
| **AI (20 Queries · 60 Papers)** | Non-Fallback & 6-Field Schema Validity | **100.0%** (`20/20` queries, `60/60` papers, `8/8` syntheses) |
| **AI Grounding & Retrieval** | Numeric Grounding · Top-3 Term Hit | **96.5%** (`55/57`) · **100.0%** |
| **AI Latency** | Async Search P50 · On-Demand Synthesis | **5.33s P50** (`8.60s` avg) · `2.11s` avg |
| **PostgreSQL (`382k` Rows)** | `EXPLAIN ANALYZE` Index Speedup | `21.98ms →` **`0.081ms`** (**271.3x** on `100k` summaries) |
| **Load & Cache (`k6` · 50 VUs)** | Throughput · Redis `/deep-dive` P50 | **110.5 req/s** (`0.00%` err) · **`14.58ms` P50** |
| **Rate Limit, Docker & Tests** | Burst Quota · Image Size · Tests | **6/9** `429` exact · **`452.9 MB`** (`-83.6%`) · **322 passed** (`83%` BE cov) |

---

## Quickstart & Tests

```bash
cp .env.example .env   # set GROQ_API_KEY and 32+ char JWT_SECRET_KEY
docker compose up --build
```

```bash
cd backend && python -m unittest discover -s app/tests -v   # 244 backend tests
cd frontend && npm test -- --watchAll=false                 # 78 frontend tests
```

---

## Known Limitations & License

- Single-instance `asyncio` jobs/SSE (restarts drop in-flight jobs) and per-process memory fallback if Redis is down.
- Repeat searches rotate via Redis `seen:papers`; `ArxivService` uses untimed `lru_cache(maxsize=32)`; PDF/S3/Argon2id/DB run synchronously in-process; admin role is granted via SQL.

MIT License · [LICENSE](LICENSE)
