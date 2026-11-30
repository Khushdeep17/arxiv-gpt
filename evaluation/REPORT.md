# arXiv-GPT — Unified Evaluation Report

All metrics below are measured directly from live codebase & isolated Docker runs (zero hardcoded values).

## Core 4 Resume Metrics

| # | Metric | Measured Result |
| :--- | :--- | :--- |
| **1** | **End-to-End AI Latency (20 Queries)** | **3.03s avg** · **2.48s P50** (`P95 4.95s`) |
| **2** | **Reliability, 6-Field Schema & Grounding** | **100.0%** reliable (`20/20`) · **100.0%** valid & non-fallback · **98.0%** (`50/51`) numeric grounding |
| **3** | **Redis Cache Hit Latency (`n=50`)** | **`12.08ms` P50** (`15.89ms` P95) (**251x** faster vs cold search) |
| **4** | **`k6` Load (up to 50 VUs) & Rate Limiting** | **127.66 req/s** (`5272` reqs, `0.00%` err, `215.08ms` P50 / `690.45ms` P95) · 6 allowed, 9 rejected of 15 (`429`) |

## Pipeline Stage Breakdown (Mean per Query)

- **Query Plan (`qwen/qwen3.8-27b`):** `0.35s`
- **arXiv Fetch:** `0.28s`
- **Critic Check / Refine:** `0.00s`
- **Parallel Summarize (`openai/gpt-oss-120b`):** `2.40s`

## Interview Quick-Defense Summary

- **Redis Cache (`~15ms` vs Cold LLM):** Repeat Deep-Dive lookups hash `(arxiv_id, model, prompt_version)` into Redis (`GET`/`SET` with TTL), bypassing LLM calls.
- **Redis Rate Limiter (`ZADD` / `ZCARD`):** Sliding-window sorted set prunes timestamps older than 60s and returns `HTTP 429` + `Retry-After` on bursts.
- **`k6` Load vs Single Request:** Single sequential Redis hits stay near ~15ms; ramping 10-50 concurrent VUs across `/history`, `/saved-papers`, and `/deep-dive` measures sustained RPS and P95 concurrency queuing.

## Dashboard

- ![Evaluation Dashboard](evaluation_dashboard.png)
