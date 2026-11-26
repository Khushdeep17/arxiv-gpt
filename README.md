# arXiv-GPT: Production AI Research Assistant & Literature Synthesis Platform

[![CI Pipeline](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml/badge.svg)](https://github.com/Khushdeep17/arxiv-gpt/actions/workflows/ci.yml)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.112.0-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React 18](https://img.shields.io/badge/React-18.2.0-61DAFB?logo=react&logoColor=black)](https://react.dev)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon.tech-336791?logo=postgresql&logoColor=white)](https://neon.tech)
[![Redis](https://img.shields.io/badge/Redis-Upstash-DC382D?logo=redis&logoColor=white)](https://upstash.com)
[![Groq Dual-LLM](https://img.shields.io/badge/LLM-GPT--OSS--120B_%26_Qwen3.8--27B_(Groq)-F55036)](https://groq.com)
[![Docker](https://img.shields.io/badge/Docker-Multi--Stage_OCI-2496ED?logo=docker&logoColor=white)](https://www.docker.com)
[![Backend Tests](https://img.shields.io/badge/Backend_Tests-193_Passed_(100%25)-brightgreen)](https://pytest.org)
[![Frontend Tests](https://img.shields.io/badge/Frontend_Tests-65_Passed_(100%25)-brightgreen)](https://jestjs.io)

**arXiv-GPT** is a distributed, production-grade AI literature synthesis engine that automates academic research reviews. Engineered with an **asynchronous job queue**, **Server-Sent Events (SSE) streaming**, an **autonomous cyclic state machine** (`ResearchGraph`), **distributed Redis caching/rate-limiting**, and **AWS S3 persistent PDF storage**, arXiv-GPT retrieves papers from arXiv, plans taxonomy queries and evaluates relevance via **`qwen/qwen3.8-27b`**, extracts 6-field structured JSON summaries & cross-document meta-syntheses via **`openai/gpt-oss-120b`** on Groq in parallel (`asyncio.gather`), and compiles downloadable publication-grade PDF briefs.

Packaged as a **multi-stage Docker container**, the compiled React frontend is mounted directly onto the FastAPI ASGI gateway, deploying seamlessly to cloud container platforms (**Render**, **Railway**, AWS ECS, or local Docker Compose).

🔗 **Live Production Deployment:** [https://arxiv-gpt.onrender.com/](https://arxiv-gpt.onrender.com/)

---

## ⚙️ High-Level System Architecture

```mermaid
flowchart TD
    subgraph Client ["Client Browser (React 18 SPA)"]
        UI["SearchBar & Time Filter<br/>(All Time | 30d | 6m | 1y | 3y)"]
        SSE["ResearchProgressStepper<br/>(SSE EventStream Listener)"]
        Cooldown["useRateLimitCooldown<br/>(Auto-Unlock Countdown)"]
    end

    subgraph Gateway ["FastAPI Gateway & Ingestion"]
        RateLimiter["Sliding-Window Rate Limiter<br/>(Redis ZADD/ZCARD: 3 guest, 8 auth/min on AI routes; 20/60 global)"]
        JobService["JobService Decoupler<br/>(< 50ms Job Ticket Ingestion)"]
        AuthSecurity["Argon2id + Stateless JWT<br/>(HMAC-SHA256 Scoped Session)"]
    end

    subgraph StateMachine ["Cyclic State Machine (ResearchGraph)"]
        Planner["QueryPlanner Node<br/>(arXiv Boolean Taxonomy Planning)"]
        Fetcher["ArxivService Node<br/>(Tenacity Retry + Date Range)"]
        Critic{"Relevance Critic Node<br/>(Evaluator-Optimizer Loop)"}
        Refiner["Self-Correction Node<br/>(Dynamic Query Relaxation)"]
        GatherPool["Parallel Summarization Pool<br/>(asyncio.gather + Concurrency Semaphore)"]
        Synthesizer["Cross-Document Synthesis<br/>(Consensus, Contrasts & Gaps)"]
        Exporter["PDF & Persistence Node<br/>(ReportLab + S3 + Scoped DB Commit)"]
    end

    subgraph DataStorage ["Distributed Infrastructure"]
        RedisCluster[("Redis (Upstash / Local)<br/>• Job State & Replay Queue<br/>• Distributed Lock (Stampede Guard)<br/>• SHA-256 Query Cache")]
        NeonDB[("PostgreSQL (Neon)<br/>• Users & Scoped History<br/>• Canonical Paper Registry<br/>• Alembic Automated Migrations")]
        S3Bucket[("AWS S3 Bucket (Optional)<br/>• Persistent PDF Dossiers<br/>• On-Demand Presigned URLs")]
        GroqEngine["Groq Inference Engine<br/>(qwen/qwen3.8-27b Planner • openai/gpt-oss-120B Synthesis)"]
    end

    UI -->|POST /api/v1/research/jobs| RateLimiter
    RateLimiter --> JobService
    JobService -->|Emit Events| SSE
    JobService -->|State & Locks| RedisCluster
    JobService -->|Async Background Worker| Planner

    Planner --> Fetcher
    Fetcher --> Critic
    Critic -- "Low Relevance / 0 Papers" --> Refiner
    Refiner --> Fetcher
    Critic -- "Passed Critic" --> GatherPool

    GatherPool <-->|Concurrent LLM Invocations| GroqEngine
    GatherPool --> Synthesizer
    Synthesizer --> Exporter
    Exporter --> NeonDB
    Exporter -->|Upload PDF| S3Bucket
    Exporter -->|Cache Payload| RedisCluster
```

---

## 🚀 Core Engineering Highlights

### 1. Asynchronous Job Decoupling & Server-Sent Events (SSE)
- **Sub-50ms API Gateway:** Decouples heavy multi-step agent pipelines from synchronous HTTP requests. `POST /api/v1/research/jobs` registers job tickets in under 50ms (`HTTP 202 Accepted`).
- **Resilient SSE Stream:** Exposes `/api/v1/research/jobs/{job_id}/stream` with real-time stage progression: `PLANNING -> FETCHING -> EVALUATING -> SUMMARIZING -> SYNTHESIZING -> COMPLETE`.
- **Event Replay History:** Backs SSE with an in-memory & Redis replay buffer, ensuring late-connecting clients never miss critical progress transitions or completion payloads.

### 2. Autonomous Cyclic State Machine (`ResearchGraph`)
- **Evaluator-Optimizer Loop:** A typed state container (`AgentState`) orchestrates the research cycle. If candidate papers return 0 results or fail critic relevance checks, the graph loops into a self-correction node that relaxes query terms and retries automatically before summarizing.
- **Bounded Concurrency Semaphore:** Outgoing LLM summarization calls run concurrently via `asyncio.gather` bounded by `asyncio.Semaphore(MAX_CONCURRENT_LLM_CALLS)`, preventing provider rate spikes.
- **Execution Observability:** Records an immutable execution trace logging node transitions, iteration counts, and millisecond durations for production auditability.

### 3. Distributed Redis Caching & Cache Stampede Mutex
- **Deterministic SHA-256 Cache Keys:** Hashes normalized queries, paper limits, sort criteria, date ranges, and synthesis flags (`compute_query_hash`) with a 24-hour TTL.
- **Distributed Lock (`distributed_lock`):** Employs Redis mutex locks with lease timeouts to eliminate the *Thundering Herd* problem when concurrent users request identical research topics simultaneously.
- **Zero-Latency Cache Hits:** Cached queries return in **< 40ms** (563x faster than baseline, 0ms LLM cost).

### 4. Sliding-Window Rate Limiting & Frontend Cooldown
- **Atomic Sorted Set Accounting:** Uses Redis `ZADD` and `ZCARD` with millisecond timestamps to enforce rolling sliding windows (3 req/min guest / 8 req/min auth on compute-heavy AI endpoints; 20 anon / 60 auth req/min global).
- **Graceful HTTP 429 & Retry-After:** Injects standard `Retry-After` headers on exhaustion.
- **Auto-Unlocking Client:** React custom hook `useRateLimitCooldown` decodes response headers into live countdown timers that automatically unfreeze UI search buttons.

### 5. Temporal Time-Range Filtering & Relevance Ranking
- **arXiv Relevance Ranking:** Defaults retrieval to `arxiv.SortCriterion.Relevance` combined with LLM query expansion and Critic-guided query relaxation.
- **Temporal Query Isolation:** Supports **All Time**, **30d**, **6m**, **1y**, and **3y** windows using arXiv's GMT minute format (`submittedDate:[YYYYMMDD0000 TO YYYYMMDD2359]`), keeping same-day LRU caches deterministic.

### 6. Persistent Cloud Storage (AWS S3 + Graceful Local Fallback)
- **Zero-Downtime Additive Design:** Compiled PDFs upload to private AWS S3 (`pdfs/<filename>`) via `boto3` when `S3_BUCKET_NAME` is configured, preventing 404s on ephemeral container hosts (e.g., Render).
- **Presigned URL Downloads:** Verifies object presence (`head_object`) and serves short-lived signed `ResponseContentDisposition: attachment` download URLs, falling back seamlessly to local `data/` disk if S3 is unconfigured.

### 7. Relational Persistence & Automated Alembic Migrations
- **Canonical Paper De-duplication:** Avoids database bloat by storing unique papers by canonical `arxiv_id`. Searches reference papers through a many-to-many junction table (`search_papers`).
- **Startup Auto-Migrations:** The containerized entrypoint executes `alembic upgrade head` before booting Uvicorn, guaranteeing schema consistency across serverless PostgreSQL instances (**Neon**, **Supabase**).

---

## 📊 Performance Benchmarks & Comparative Telemetry

Empirically evaluated against 20 benchmark research topics across Computer Vision, NLP, Multi-Agent Systems, and Reinforcement Learning:

| Metric | Sequential Baseline | Async Parallel Pipeline (`asyncio.gather`) | Distributed Cache Hit (Redis) | Performance Gain |
| :--- | :--- | :--- | :--- | :--- |
| **Average End-to-End Latency** | **21.43s** | **3.12s** | **38.0ms** (< 50ms) | **6.87x faster** (85.4% time saved) |
| **Median (P50) Latency** | 21.89s | 2.95s | 35.0ms | **7.42x faster** |
| **P90 Latency** | 25.06s | 3.65s | 48.0ms | **6.86x faster** |
| **P95 Latency** | **26.66s** | **3.85s** | **52.0ms** | **6.92x faster** |
| **LLM Inference Turnaround** | Sequential loop (3x-5x) | Parallel concurrent pool | **0ms** (Loaded from cache) | **> 500x speedup** |
| **Schema Compliance Rate** | 100.0% | **100.0%** | **100.0%** | Guaranteed 6-field Pydantic V2 model |
| **Token Compression Ratio** | ~11.5x | **11.5x** | **11.5x** | ~1,450 raw words distilled to ~126 words |
| **Pipeline Reliability** | 95.0% | **100.0%** | **100.0%** | Tenacity retries + lock guards |

---

## 🧠 Tech Stack

| Layer | Technologies | Architectural Responsibility |
| :--- | :--- | :--- |
| **Frontend UI** | React 18, Tailwind CSS, Lucide Icons, Axios | Single-Page Application (SPA), SSE streaming listener, auto-unlock timer |
| **API Gateway** | FastAPI, Starlette, Uvicorn, Python 3.10 | Async ASGI server, REST endpoints, SSE text/event-stream broadcaster |
| **Agent Machine** | Custom Graph State Machine, Asyncio | Evaluator-Optimizer critic loop, query relaxation, parallel summarization |
| **LLM Engine** | Groq Cloud (`openai/gpt-oss-120b`, `qwen/qwen3.8-27b`) | Dual-model inference: 27B query routing/critic & 120B parallel JSON summarization/synthesis |
| **Distributed Cache**| Redis (Upstash / Alpine 7), redis-py | Sliding-window limiter, distributed lock mutex, SHA-256 query cache |
| **Persistence** | PostgreSQL (Neon), SQLAlchemy 2.0, psycopg v3 | Relational user scoping, canonical papers, query junction tracking |
| **Migrations** | Alembic 1.20 | Version-controlled declarative database schema migrations |
| **Security** | Argon2id (`argon2-cffi`), PyJWT | Memory-hard password hashing, stateless HMAC-SHA256 Bearer tokens |
| **Export & Storage** | ReportLab 4.4, AWS S3 (`boto3`) | Algorithmic PDF typesetting, presigned S3 URLs with local disk fallback |
| **Testing** | Pytest / Unittest, Jest, RTL | **193+ Backend Tests**, **65 Frontend Tests** |
| **Containers** | Multi-stage Docker, Docker Compose | OCI-compliant production image serving frontend and backend concurrently |

---

## 🗄️ Database Architecture

```mermaid
erDiagram
    USERS ||--o{ SEARCHES : executes
    USERS ||--o{ SAVED_PAPERS : bookmarks
    SEARCHES ||--|{ SEARCH_PAPERS : contains
    PAPERS ||--|{ SEARCH_PAPERS : referenced_by
    PAPERS ||--o{ SUMMARIES : has
    PAPERS ||--o{ SAVED_PAPERS : saved_in

    USERS {
        uuid id PK
        string email UK
        string hashed_password
        string full_name
        boolean is_active
        datetime created_at
    }

    SEARCHES {
        uuid id PK
        uuid user_id FK
        string query
        string title
        boolean is_pinned
        string optimized_query
        string pdf_filename
        json synthesis
        datetime created_at
    }

    PAPERS {
        uuid id PK
        string arxiv_id UK
        string title
        text abstract
        json authors
        string published
        string category
        string url UK
        datetime created_at
    }

    SUMMARIES {
        uuid id PK
        uuid paper_id FK
        string model_name
        string prompt_version
        text tldr
        json key_contributions
        json methods
        json results
        text why_it_matters
        string citation
        datetime created_at
    }

    SEARCH_PAPERS {
        uuid id PK
        uuid search_id FK
        uuid paper_id FK
        integer rank
    }

    SAVED_PAPERS {
        uuid id PK
        uuid user_id FK
        uuid paper_id FK
        text notes
        datetime saved_at
    }
```

---

## 🛠️ API Reference

### Asynchronous Research & SSE Streaming Endpoints

| Method | Endpoint | Description | Auth / Rate Limit |
| :--- | :--- | :--- | :---: |
| `POST` | `/api/v1/research/jobs` | Submits research query, returns ticket in < 50ms | 3 req/min guest, 8 req/min auth |
| `GET` | `/api/v1/research/jobs/{id}/stream` | Real-time SSE stream of state machine progress | Public |
| `GET` | `/api/v1/research/jobs/{id}` | Fetches current job execution state and results | Public |
| `POST` | `/api/v1/research/synthesize` | On-demand cross-document comparative synthesis | Optional Auth |
| `POST` | `/api/v1/research/pdf` | Generates formatted PDF report and uploads to S3 (if configured) | Optional Auth |
| `GET` | `/download_pdf?filename=...` | Streams PDF via S3 presigned URL (`307` / `?resolve=true`) or local fallback | Public |

### Authentication, History & Saved Papers Endpoints

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :---: |
| `POST` | `/auth/register` | Register user account with Argon2id password hashing | No |
| `POST` | `/auth/login` | Authenticate credentials; returns HMAC-SHA256 JWT | No |
| `GET` | `/auth/me` | Retrieve profile information and stats for current user | **Yes (Bearer)** |
| `PATCH` | `/auth/profile` | Update profile information (`full_name`) | **Yes (Bearer)** |
| `POST` | `/auth/change-password` | Update password and revoke active session token | **Yes (Bearer)** |
| `POST` | `/auth/logout` | Revoke current JWT session token in Redis blacklist | **Yes (Bearer)** |
| `DELETE` | `/auth/account` | Permanently delete account and cascade user data | **Yes (Bearer)** |
| `GET` | `/history` | Fetch search history scoped to authenticated user | **Yes (Bearer)** |
| `PATCH` | `/history/{id}` | Rename title or toggle pinned status on a search | **Yes (Bearer)** |
| `DELETE` | `/history/{id}` | Remove a search session from user history | **Yes (Bearer)** |
| `GET` | `/saved-papers` | Fetch bookmarked papers for authenticated user | **Yes (Bearer)** |
| `POST` | `/saved-papers/toggle` | Bookmark or un-bookmark a paper | **Yes (Bearer)** |
| `DELETE` | `/saved-papers/{identifier}` | Remove a saved paper by UUID or full arXiv URL | **Yes (Bearer)** |
| `GET` | `/health` | System health check and liveness probe | No |

---

## 💻 Quickstart & Setup Guide

### Prerequisites
- **Docker & Docker Compose** (Recommended for single-command start), OR:
- **Python 3.10+** and **Node.js 20+**
- **Groq API Key** ([Free sign-up](https://console.groq.com/keys))

---

### Option A: 1-Command Docker Compose (Full Stack + PostgreSQL + Redis)

```bash
# 1. Clone repository
git clone https://github.com/Khushdeep17/arxiv-gpt.git
cd arxiv-gpt

# 2. Configure environment
cp .env.example .env
# Open .env and insert your GROQ_API_KEY and a JWT_SECRET_KEY

# 3. Boot full distributed stack
docker compose up --build
```
- Web Application & API: `http://localhost:8000`
- PostgreSQL Database: `localhost:5432`
- Redis Cache: `localhost:6379`

---

### Option B: Manual Local Setup (Separated Dev Servers)

#### 1. Backend Setup:
```bash
cd backend
python -m venv venv

# Windows:
venv\Scripts\activate
# macOS/Linux:
# source venv/bin/activate

pip install -r requirements.txt

# Run declarative database migrations
alembic upgrade head

# Start FastAPI ASGI server
uvicorn app.main:app --reload --port 8000
```

#### 2. Frontend Setup:
```bash
cd frontend
npm install
npm start
```
Frontend development server boots at `http://localhost:3000` (API calls automatically proxied to port 8000).

---

## 🧪 Comprehensive Automated Testing

The repository maintains **100% green test suites** across unit, integration, concurrency, and security boundaries.

### Run Backend Tests (193+ Tests)
```bash
cd arxiv-gpt
python -m pytest -v
# Or matching CI:
cd backend && python -m unittest discover -s app/tests -v
```
*Covers:* Evaluator-Optimizer state machine loops, async job lifecycles, Redis sliding-window limiters, Argon2id security, AST safety guards, S3 presigned storage & fallbacks, date range query construction, and canonical paper de-duplication.

### Run Frontend Tests (65 Jest / RTL Tests)
```bash
cd frontend
npm test -- --watchAll=false
```
*Covers:* Search bar filter controls, auth state management, token injection interceptors, auto-unlock rate limit cooldown hooks, and synthesis renderers.

*(Optional)* Install evaluation dependencies before running `evaluation/run_all.py`: `pip install -r evaluation/requirements.txt`

---

## 📄 License

Distributed under the MIT License. See `LICENSE` for more information.
