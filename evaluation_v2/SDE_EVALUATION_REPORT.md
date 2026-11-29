# arXiv-GPT — Verified SDE & Systems Benchmark Report

> **Evaluated:** `2026-11-28T18:13:00Z` · **Stack:** Dockerized FastAPI + PostgreSQL 16 + Redis 7 + `grafana/k6`

All measurements below were collected against an **isolated local Docker Compose stack** (`docker-compose.eval.yml`).

---

## 1. PostgreSQL Scale & Composite B-Tree Indexing (`EXPLAIN ANALYZE`)

Seeded **382,000 relational rows** (`2,000` users, `50,000` papers, `100,000` summaries, `50,000` searches, `150,000` search_papers, `30,000` saved_papers):

| Query Workload | Index Used | Seq Scan (No Index) | Index Scan (With Index) | Speedup |
| :--- | :--- | :--- | :--- | :--- |
| Summary Cache Lookup (100k rows) | `idx_summary_lookup` | 21.98ms (5056 blks) | **0.081ms** (4 blks) | **271.3x** (-99.6%) |
| User Search History (50k rows) | `idx_searches_user_pinned_created` | 7.46ms (1536 blks) | **0.123ms** (23 blks) | **60.6x** (-98.4%) |
| User Saved Papers (30k rows) | `idx_saved_papers_user_saved_at` | 2.61ms (480 blks) | **0.291ms** (17 blks) | **9.0x** (-88.9%) |

---

## 2. `k6` Load & Stress Test (`grafana/k6`)

- **Total Requests Executed:** `4602` requests (`110.5 req/s` overall across scenarios, **0.00% error rate**)
- **Global Request Duration:** Avg `350.2ms`, P50 `201.81ms`, **P95 `1154.39ms`**

| Endpoint Scenario | P50 Latency | P95 Latency | Max Latency |
| :--- | :--- | :--- | :--- |
| `GET /health` (50 constant VUs) | 191.5ms | **315.43ms** | 401.04ms |
| `POST /api/v1/research/deep-dive` (Redis Cache Hit, 10–50 VUs) | 870.54ms | **1413.32ms** | 1970.97ms |
| `GET /saved-papers` (Auth + PG Indexed, 10–50 VUs) | 826.17ms | **1263.87ms** | 1420.27ms |
| `GET /history` (Auth + 4-Table `selectinload`, 10–50 VUs) | 893.44ms | **1337.63ms** | 1932.37ms |

---

## 3. Caching, Rate Limiting, Auth & Build Metrics

- **Redis Cache Hit (`POST /api/v1/research/deep-dive`, n=50):** P50 `14.58ms` · P95 **`22.68ms`**
- **PostgreSQL 100k-Row Cache Hit (`POST /api/v1/research/deep-dive`, n=50):** P50 `14.08ms` · P95 **`16.72ms`**
- **Redis Sliding-Window Rate Limiter (`ZADD/ZCARD`):** 15 concurrent guest requests against 6/min route limit -> **6 allowed**, **9 rejected (`HTTP 429` + `Retry-After`)**
- **JWT Blacklist Revocation (`POST /auth/logout`):** Verified immediate `200 -> 401` invalidation
- **Docker Multi-Stage Image Size:** `2765.2 MB` single-stage -> **`452.9 MB`** 3-stage (**-83.6%**, saved 2312.3 MB)
- **Automated Test Suite:** **322 passing tests** (244 backend `pytest`/`unittest` with **83%** app coverage + 78 frontend Jest tests across 15 suites)

---

- Chart: `figures/fig6_sde_systems_benchmarks.png`
