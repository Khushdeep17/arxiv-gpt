# arXiv-GPT — Verified AI Evaluation & Benchmark Report

> **Evaluated:** `2026-11-28T17:37:17Z` · **Planner:** `qwen/qwen3.8-27b` · **Summarizer/Synthesis:** `openai/gpt-oss-120b` · **Semaphore Cap:** `3`

All metrics below were measured empirically from live `ResearchGraph`, `SummarizerService`, `SynthesisService`, and `pdf_extractor_service` runs (`db=None`), with **zero hardcoded telemetry** and strict non-fallback checking (`is_valid_structured_summary()` + Pydantic V2).

---

## 1. 20-Query Multi-Domain Pipeline Evaluation (16 Frontend Suggestions + 4 Cross-Domain)

Evaluated **20 queries** across 4 tiers (`A_LLM`, `B_Vision`, `C_Systems`, `D_Cross`) covering **60 retrieved arXiv papers**:

| Metric | Measured Value | Notes |
| :--- | :--- | :--- |
| **Pipeline Success Rate** | **100.0%** (20/20) | End-to-end execution without unhandled errors |
| **6-Field Pydantic Schema Compliance** | **100.0%** | Strict `Summary` model (`tldr`, `key_contributions`, `methods`, `results`, `why_it_matters`, `citation`) |
| **Non-Fallback LLM Rate (Summaries)** | **100.0%** | Verifies real LLM extraction (excludes `_fallback_summary()` stubs) |
| **6-Field Completeness** | **100.0%** | All 6 schema sections substantively populated |
| **Cross-Paper Synthesis Non-Fallback** | **100.0%** (8 tiered queries, 2.11s avg) | 4-field `Synthesis` Pydantic V2 contract |
| **Numeric Metric Grounding** | **96.5%** (55/57) | Quantitative metrics in `methods`/`results` verified in source text |
| **Retrieval Term Hit Rate (Top-3)** | **100.0%** (Top-1: **100.0%**) | Automated query/plan term alignment (`TF-IDF cos=0.217`) |
| **Async Search + Summarize Latency** | **8.60s avg** (P50: **5.33s**, P95: **20.37s**) | `plan` (1.18s) + `fetch` (0.80s) + `parallel_summarize` (5.78s) |
| **Structured Card Density** | `164w` abstract -> `199w` 6-field card | Converts prose paragraphs into scannable 6-field JSON (`0.83x` ratio) |

---

## 5. Generated Figures

- `figures/fig1_latency_and_tiers.png`
- `figures/fig2_sequential_vs_parallel.png`
- `figures/fig3_quality_and_grounding.png`
- `figures/fig4_deep_dive_ablation.png`
- `figures/fig5_per_query_heatmap.png`
