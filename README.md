# arXiv-GPT

[![CI Pipeline](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml/badge.svg)](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.112.0-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React 18](https://img.shields.io/badge/React-18.2.0-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)](https://redis.io)
[![Tests](https://img.shields.io/badge/Tests-322_Passed-brightgreen)](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml)

**arXiv-GPT** is an async full-stack AI research assistant that turns free-text queries into structured 6-field paper summaries, cross-document syntheses, and downloadable PDF briefings streamed over Server-Sent Events (SSE).

**Live Demo:** [https://arxiv-gpt.onrender.com/](https://arxiv-gpt.onrender.com/)

---

## System Architecture & Visual Proof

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

![arXiv-GPT Unified 4-Metric Evaluation Dashboard](evaluation/evaluation_dashboard.png)

---

## Tech Stack

- **Frontend:** React 18, Tailwind CSS, React Router, Axios
- **Backend:** Python 3.10, FastAPI, Uvicorn, Pydantic v2, httpx, `asyncio` / SSE
- **AI & Document Engine:** Groq SDK (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`), `arxiv`, `pypdf`, `reportlab`
- **Database & Cache:** PostgreSQL 16 (Neon), SQLAlchemy 2.0, `psycopg` v3, Alembic, Redis 7 (Upstash), AWS S3 (`boto3`)
- **Auth & DevOps:** `argon2-cffi`, `PyJWT`, Google OAuth2, Resend, Docker (multi-stage), GitHub Actions

---

## Key Features

- **Autonomous Agentic Pipeline (`ResearchGraph`):** `qwen/qwen3.8-27b` plans arXiv taxonomy queries and self-corrects low-relevance retrievals via a critic loop before dispatching concurrent `openai/gpt-oss-120b` summarization pools over **SSE** (`202 Accepted` async job tickets).
- **Strict 6-Field Extraction & PDF Deep Dives:** Enforces deterministic Pydantic v2 schemas (`TL;DR`, `Key Contributions`, `Methods`, `Results`, `Why It Matters`, `Citation`), supports on-demand full-PDF parsing (`pypdf`) and cross-paper synthesis, and compiles shareable **ReportLab** PDFs stored in **AWS S3**.
- **Multi-Tier Caching & Sliding-Window Throttling:** Serves repeat Deep Dives from **Redis L1 / PostgreSQL L2** caches (`sha256` keys) while enforcing per-IP/per-user burst quotas via Redis sorted-set (`ZADD`/`ZCARD`) sliding windows (`HTTP 429` + `Retry-After`).
- **Production Auth & RBAC:** Supports **Argon2id** password hashing, stateless **JWT** auth with Redis logout blacklists, **Google OAuth2**, **Resend** password-reset emails, bookmarking, search history persistence, and an **Admin** telemetry dashboard.

---

## Verified Benchmarks

Full breakdown: [Unified Evaluation Report](evaluation/REPORT.md)

| # | Metric | Measured Result |
| :--- | :--- | :--- |
| **1** | **End-to-End AI Latency (`20` Queries · `60` Papers)** | **`2.48s` P50** · **`3.03s` avg** (`P95 4.95s`) |
| **2** | **Reliability, 6-Field Schema & Numeric Grounding** | **`100.0%`** reliable (`20/20`) · **`100.0%`** valid & non-fallback · **`98.0%`** (`50/51`) grounded |
| **3** | **Single-Request Redis Cache Hit (`n=50`)** | **`12.08ms` P50** (`15.89ms` P95 · **`251x` faster** vs cold search) |
| **4** | **`k6` Load (`50` VUs) · Rate Limit · Tests** | **`127.66 req/s`** (`5,272` reqs, `0.00%` err, `690.5ms` P95) · **6 allowed, 9 rejected of 15** (`429`) · **322 passed** |

---

## Author & Contact

- **Khushdeep Singh** — B.Tech DSAI, IIIT Naya Raipur
- **GitHub:** [Khushdeep17](https://github.com/Khushdeep17) · **LinkedIn:** [Khushdeep Singh](https://www.linkedin.com/in/khushdeep-singh-5560b9252/) · **Google Scholar:** [Profile](https://scholar.google.com/citations?user=V8a3FDAAAAAJ&hl=en)
- **Email:** [khushdeep22102@iiitnr.edu.in](mailto:khushdeep22102@iiitnr.edu.in)
