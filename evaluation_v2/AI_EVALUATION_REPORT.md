# arXiv-GPT — Verified AI Evaluation & Benchmark Report

> **Evaluated:** `2026-11-29T09:13:47Z` · **Planner:** `qwen/qwen3.8-27b` · **Summarizer/Synthesis:** `openai/gpt-oss-120b` · **Semaphore Cap:** `3`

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

## 2. Controlled Ablation: Sequential Loop vs. `asyncio.gather` Parallel Pool

Both modes summarized the **exact same retrieved paper sets** with clean Groq TPM budgets:

| Batch Size | Sequential E2E (LLM Stage) | Async Parallel E2E (LLM Stage) | E2E Speedup | LLM Stage Speedup |
| :--- | :--- | :--- | :--- | :--- |
| **N = 3 papers** (1 queries) | 7.26s (6.40s) | **11.21s (10.35s)** | **0.65x** (--54.5%) | **0.62x** |

---

## 3. Self-Correction Critic Loop (`evaluate_relevance` -> `refine_query`)

- **Adversarial / Niche Queries Tested:** 4
- **Query Refinement Triggered:** 1/4 queries
- **Refinement Recovery Rate:** **100.0%** (1/1 recovered after relaxation; 4/4 overall success)

---

## 4. Full-PDF Deep Dive Balanced Slicing & Information Gain

Evaluated across **4 landmark arXiv PDFs** (avg **22.8 pages**):

- **PDF Token Budget Compression (`slice_balanced_text`):** `89,321` raw chars -> `13,488` chars (**81.0% reduction**, fitting Groq 8K TPM ceiling)
- **Full-PDF Compression to Structured Brief:** **17.6x** (`raw PDF words -> structured Deep Dive words`)
- **Abstract Scan vs. Full-PDF Deep Dive:** `197` words -> **`738` words** (**3.78x** technical detail expansion)
- **Full-PDF Non-Fallback Rate:** **100.0%** · **Full-PDF Numeric Grounding:** **98.7%**

---

## 5. Generated Figures

- `figures/fig1_latency_and_tiers.png`
- `figures/fig2_sequential_vs_parallel.png`
- `figures/fig3_quality_and_grounding.png`
- `figures/fig4_deep_dive_ablation.png`
- `figures/fig5_per_query_heatmap.png`
