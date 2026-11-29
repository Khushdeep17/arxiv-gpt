"""
arXiv-GPT AI Pipeline Evaluation Runner (evaluation_v2)
=======================================================
Runs four genuine, non-hardcoded AI evaluations directly against the
production ResearchGraph, SummarizerService, SynthesisService, and
pdf_extractor_service modules (with db=None so cloud Postgres/Redis are untouched):

  1. 20-Query Multi-Domain Pipeline Evaluation (16 frontend pool + 4 cross-domain)
     + 8-Query Cross-Document Synthesis Evaluation (2 per tier)
  2. Controlled Sequential vs Async Parallel (asyncio.gather) Ablation on identical papers
  3. Self-Correction Critic Loop (evaluate_relevance -> refine_query) Recovery Check
  4. Full-PDF Deep Dive Slicing (slice_balanced_text) & Information Gain Benchmark

Uses a Groq TPM bucket pacer (`ensure_groq_budget`) so timed runs measure true
unthrottled latency instead of artificial 8K TPM cooldown retries.
"""

import argparse
import asyncio
import csv
import io
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from pypdf import PdfReader

# Ensure backend/ and repo root are importable
REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.agent.research_graph import ResearchGraph, _GROQ_SEMAPHORE
from app.core.config import settings
from app.services.arxiv_service import ArxivService
from app.services.pdf_extractor_service import (
    _MAX_EXTRACTED_CHARS,
    _MAX_EXTRACTED_PAGES,
    extract_text_from_pdf_bytes,
)
from app.services.query_planner import QueryPlanner, plan_to_arxiv_query
from app.services.summarizer_service import SummarizerService, _get_async_client
from app.services.synthesis_service import SynthesisService

from evaluation_v2.metrics import (
    compute_compression_metrics,
    compute_numeric_grounding,
    compute_retrieval_relevance,
    count_field_words,
    validate_summary_record,
    validate_synthesis_record,
)
from evaluation_v2.queries import (
    ABLATION_QUERIES,
    CRITIC_TEST_QUERIES,
    DEEP_DIVE_PAPERS,
    EVAL_QUERIES,
)

logging.basicConfig(level=logging.WARNING, format="%(levelname)s:%(name)s:%(message)s")

RESULTS_DIR = Path(__file__).resolve().parent / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def _trace_duration_ms(trace: list[dict], node_name: str) -> float:
    return round(
        sum(float(step.get("duration_ms", 0.0)) for step in trace if step.get("node") == node_name),
        2,
    )


async def ensure_groq_budget(min_tokens: int = 4200, model_name: str | None = None) -> None:
    """
    Check Groq's live `x-ratelimit-remaining-tokens` header and sleep only the exact
    seconds needed to refill up to `min_tokens`, preventing 429 retry noise during benchmarks.
    """
    target_model = model_name or settings.SUMMARY_MODEL_NAME
    client = _get_async_client()

    for _ in range(4):
        try:
            raw_resp = await client.chat.completions.with_raw_response.create(
                model=target_model,
                messages=[{"role": "user", "content": "."}],
                max_tokens=1,
                temperature=0.0,
            )
            hdrs = {k.lower(): v for k, v in raw_resp.headers.items()}
            limit = int(hdrs.get("x-ratelimit-limit-tokens", "8000"))
            remaining = int(hdrs.get("x-ratelimit-remaining-tokens", str(limit)))
            if remaining >= min_tokens:
                return
            needed = min_tokens - remaining
            refill_per_sec = max(limit / 60.0, 50.0)
            wait_s = min(62.0, (needed / refill_per_sec) + 1.5)
            print(f"   [TPM pacer: {remaining}/{limit} tokens left -> sleeping {wait_s:.1f}s]")
            await asyncio.sleep(wait_s)
        except Exception as exc:
            msg = str(exc).lower()
            if "429" in msg or "rate_limit" in msg:
                print("   [TPM pacer: bucket exhausted -> sleeping 20.0s]")
                await asyncio.sleep(20.0)
            else:
                await asyncio.sleep(5.0)
                return


async def run_20_query_evaluation(max_results: int = 3) -> list[dict[str, Any]]:
    """
    Run all 20 multi-domain queries through ResearchGraph (default search path:
    Plan -> Fetch -> Evaluate/Refine -> Parallel Summarize) with TPM pacing,
    then evaluate on-demand Cross-Document Synthesis on 8 tiered queries (2/tier).
    """
    print("\n" + "=" * 72)
    print("  [1/4] 20-Query Multi-Domain AI Pipeline Evaluation (ResearchGraph)")
    print("=" * 72)

    records: list[dict[str, Any]] = []
    synth_records: list[dict[str, Any]] = []
    synth_target_queries = {q["query"] for q in ABLATION_QUERIES}
    total = len(EVAL_QUERIES)

    for idx, item in enumerate(EVAL_QUERIES, start=1):
        query = item["query"]
        tier = item["tier"]
        from_fe = item["from_frontend_pool"]

        await ensure_groq_budget(min_tokens=4200)
        print(f"[{idx:02d}/{total}] ({tier}) {query}")

        t0 = time.perf_counter()
        error_msg = None
        success = False
        state: dict[str, Any] = {}

        try:
            state = await ResearchGraph.run(
                raw_query=query,
                max_results=max_results,
                generate_pdf=False,
                generate_synthesis=False,
                db=None,
                user_id=None,
                diversify=False,
            )
            search_latency = time.perf_counter() - t0
            success = True
        except Exception as exc:
            search_latency = time.perf_counter() - t0
            error_msg = str(exc)
            print(f"   FAIL ({search_latency:.2f}s): {error_msg[:100]}")

        papers = state.get("enriched_papers") or []
        trace = state.get("execution_trace") or []
        plan = state.get("query_plan")

        paper_validations = [validate_summary_record(p.get("summary")) for p in papers]
        compression_list = [
            compute_compression_metrics(p.get("abstract", ""), p.get("summary", {}))
            for p in papers
        ]
        grounding_list = [
            compute_numeric_grounding(p.get("abstract", ""), p.get("summary", {}))
            for p in papers
        ]
        retrieval = compute_retrieval_relevance(query, plan, papers)

        n_papers = len(papers)
        pydantic_rate = (
            sum(1 for v in paper_validations if v["pydantic_valid"]) / n_papers
            if n_papers
            else 0.0
        )
        non_fallback_rate = (
            sum(1 for v in paper_validations if v["non_fallback"]) / n_papers
            if n_papers
            else 0.0
        )
        avg_completeness = (
            float(np.mean([v["completeness"] for v in paper_validations]))
            if n_papers
            else 0.0
        )
        avg_summary_words = (
            float(np.mean([v["total_words"] for v in paper_validations]))
            if n_papers
            else 0.0
        )
        avg_source_words = (
            float(np.mean([c["source_words"] for c in compression_list]))
            if n_papers
            else 0.0
        )
        valid_cr = [c["compression_ratio"] for c in compression_list if c["compression_ratio"]]
        avg_compression = float(np.mean(valid_cr)) if valid_cr else None

        total_checked_nums = sum(g["checked_numbers"] for g in grounding_list)
        total_grounded_nums = sum(g["grounded_numbers"] for g in grounding_list)
        ungrounded_samples = [
            tok for g in grounding_list for tok in (g.get("ungrounded_samples") or [])
        ]
        query_grounding_rate = (
            (total_grounded_nums / total_checked_nums) if total_checked_nums > 0 else None
        )

        avg_tldr_w = float(np.mean([count_field_words(p.get("summary", {}), "tldr") for p in papers])) if n_papers else 0.0
        avg_contrib_w = float(np.mean([count_field_words(p.get("summary", {}), "key_contributions") for p in papers])) if n_papers else 0.0
        avg_methods_w = float(np.mean([count_field_words(p.get("summary", {}), "methods") for p in papers])) if n_papers else 0.0
        avg_results_w = float(np.mean([count_field_words(p.get("summary", {}), "results") for p in papers])) if n_papers else 0.0
        avg_why_w = float(np.mean([count_field_words(p.get("summary", {}), "why_it_matters") for p in papers])) if n_papers else 0.0

        plan_ms = _trace_duration_ms(trace, "plan_query")
        fetch_ms = _trace_duration_ms(trace, "fetch_papers")
        eval_ms = _trace_duration_ms(trace, "evaluate_relevance")
        refine_ms = _trace_duration_ms(trace, "refine_query")
        summarize_ms = _trace_duration_ms(trace, "parallel_summarize")
        refined = any(step.get("node") == "refine_query" for step in trace)

        # Evaluate on-demand Cross-Document Synthesis on 8 representative tiered queries
        synth_valid = ""
        synth_non_fb = ""
        synth_s = ""
        if query in synth_target_queries and papers:
            await ensure_groq_budget(min_tokens=2600)
            ts0 = time.perf_counter()
            synth_obj = await SynthesisService.synthesize_async(papers, query)
            synth_dur = time.perf_counter() - ts0
            sval = validate_synthesis_record(synth_obj)
            synth_valid = sval["pydantic_valid"]
            synth_non_fb = sval["non_fallback"]
            synth_s = round(synth_dur, 3)
            synth_records.append({
                "query": query,
                "tier": tier,
                "synthesis_s": synth_s,
                "e2e_with_synthesis_s": round(search_latency + synth_dur, 3),
                "synthesis_valid": synth_valid,
                "synthesis_non_fallback": synth_non_fb,
            })

        rec = {
            "query": query,
            "tier": tier,
            "from_frontend_pool": from_fe,
            "success": success and n_papers > 0,
            "error": error_msg or "",
            "search_latency_s": round(search_latency, 3),
            "synthesis_s": synth_s,
            "plan_ms": plan_ms,
            "fetch_ms": fetch_ms,
            "eval_ms": eval_ms,
            "refine_ms": refine_ms,
            "summarize_ms": summarize_ms,
            "iterations": state.get("iteration", 1),
            "refined": refined,
            "papers_returned": n_papers,
            "pydantic_valid_rate": round(pydantic_rate, 3),
            "non_fallback_rate": round(non_fallback_rate, 3),
            "completeness": round(avg_completeness, 3),
            "synthesis_valid": synth_valid,
            "synthesis_non_fallback": synth_non_fb,
            "avg_source_words": round(avg_source_words, 1),
            "avg_summary_words": round(avg_summary_words, 1),
            "compression_ratio": round(avg_compression, 3) if avg_compression else "",
            "tldr_words": round(avg_tldr_w, 1),
            "contrib_words": round(avg_contrib_w, 1),
            "methods_words": round(avg_methods_w, 1),
            "results_words": round(avg_results_w, 1),
            "why_words": round(avg_why_w, 1),
            "checked_numbers": total_checked_nums,
            "grounded_numbers": total_grounded_nums,
            "numeric_grounding_rate": round(query_grounding_rate, 3) if query_grounding_rate is not None else "",
            "ungrounded_samples": "; ".join(ungrounded_samples[:8]),
            "retrieval_term_hit_rate": retrieval["term_hit_rate"],
            "retrieval_top1_match": retrieval["top1_term_match"],
            "retrieval_tfidf_mean": retrieval["tfidf_cosine_mean"],
            "optimized_query": state.get("current_search_query", ""),
        }
        records.append(rec)

        g_str = f"{query_grounding_rate * 100:.0f}%" if query_grounding_rate is not None else "n/a"
        cr_str = f"{avg_compression:.2f}x" if avg_compression else "n/a"
        s_str = f" | synth={synth_s}s" if synth_s != "" else ""
        print(
            f"   -> {search_latency:.2f}s{s_str} | papers={n_papers} | "
            f"non_fallback={non_fallback_rate * 100:.0f}% | schema={pydantic_rate * 100:.0f}% | "
            f"cr={cr_str} | grounding={g_str}"
        )

    _write_csv(RESULTS_DIR / "eval_results.csv", records)
    if synth_records:
        _write_csv(RESULTS_DIR / "synthesis_results.csv", synth_records)
    print(f"\nSaved 20-query evaluation -> {RESULTS_DIR / 'eval_results.csv'}")
    return records


async def run_parallel_ablation() -> list[dict[str, Any]]:
    """
    Controlled ablation comparing Sequential vs asyncio.gather Parallel summarization
    on the EXACT same fetched paper set per query with fresh Groq TPM budget before each mode.
    Tests N=3 across 8 queries (2/tier) plus N=5 on 2 queries to measure batch scaling.
    """
    print("\n" + "=" * 72)
    print("  [2/4] Controlled Sequential vs Async Parallel (asyncio.gather) Ablation")
    print("=" * 72)

    ablation_configs = [(q, 3) for q in ABLATION_QUERIES] + [
        (ABLATION_QUERIES[0], 5),
        (ABLATION_QUERIES[2], 5),
    ]
    records: list[dict[str, Any]] = []

    for idx, (item, batch_n) in enumerate(ablation_configs, start=1):
        query = item["query"]
        tier = item["tier"]
        print(f"[{idx:02d}/{len(ablation_configs)}] (N={batch_n}, {tier}) {query}")

        # Cold planning + arXiv retrieval once so both modes summarize identical papers
        ArxivService._cached_search.cache_clear()
        t_plan0 = time.perf_counter()
        plan = await QueryPlanner.plan_async(query)
        opt_query = plan_to_arxiv_query(plan)
        plan_s = time.perf_counter() - t_plan0

        t_fetch0 = time.perf_counter()
        papers, _ = await ArxivService.fetch_papers_async(
            opt_query, max_results=batch_n, diversify=False
        )
        fetch_s = time.perf_counter() - t_fetch0

        if not papers:
            print("   -> skipped (0 papers returned)")
            continue

        needed_tokens = 4200 if len(papers) <= 3 else 6200

        # 1. Sequential Baseline (1 paper at a time)
        await ensure_groq_budget(min_tokens=needed_tokens)
        t_seq0 = time.perf_counter()
        seq_summaries = []
        for p in papers:
            seq_summaries.append(await SummarizerService.summarize_async(dict(p)))
        seq_summarize_s = time.perf_counter() - t_seq0

        # 2. Async Parallel Pipeline (asyncio.gather bounded by _GROQ_SEMAPHORE)
        await ensure_groq_budget(min_tokens=needed_tokens)

        async def _sem_summarize(paper_obj: dict):
            async with _GROQ_SEMAPHORE:
                return await SummarizerService.summarize_async(dict(paper_obj))

        t_par0 = time.perf_counter()
        par_summaries = await asyncio.gather(*[_sem_summarize(p) for p in papers])
        par_summarize_s = time.perf_counter() - t_par0

        seq_e2e_s = plan_s + fetch_s + seq_summarize_s
        par_e2e_s = plan_s + fetch_s + par_summarize_s
        summ_speedup = seq_summarize_s / max(par_summarize_s, 1e-6)
        e2e_speedup = seq_e2e_s / max(par_e2e_s, 1e-6)

        seq_ok = sum(1 for s in seq_summaries if validate_summary_record(s)["non_fallback"])
        par_ok = sum(1 for s in par_summaries if validate_summary_record(s)["non_fallback"])

        if seq_ok == 0 or par_ok == 0:
            print(f"   -> aborting remaining ablation (quota/fallback hit: seq_ok={seq_ok}, par_ok={par_ok})")
            break

        records.append({
            "query": query,
            "tier": tier,
            "batch_size": len(papers),
            "plan_s": round(plan_s, 3),
            "fetch_s": round(fetch_s, 3),
            "seq_summarize_s": round(seq_summarize_s, 3),
            "par_summarize_s": round(par_summarize_s, 3),
            "seq_e2e_s": round(seq_e2e_s, 3),
            "par_e2e_s": round(par_e2e_s, 3),
            "summarize_speedup": round(summ_speedup, 2),
            "e2e_speedup": round(e2e_speedup, 2),
            "e2e_latency_reduction_pct": round(((seq_e2e_s - par_e2e_s) / seq_e2e_s) * 100, 1),
            "seq_non_fallback": f"{seq_ok}/{len(papers)}",
            "par_non_fallback": f"{par_ok}/{len(papers)}",
        })

        print(
            f"   -> Seq: {seq_e2e_s:.2f}s (LLM {seq_summarize_s:.2f}s) | "
            f"Par: {par_e2e_s:.2f}s (LLM {par_summarize_s:.2f}s) | "
            f"Speedup: {e2e_speedup:.2f}x E2E ({summ_speedup:.2f}x LLM)"
        )

    csv_path = RESULTS_DIR / "ablation_results.csv"
    _write_csv(csv_path, records)
    print(f"\nSaved controlled ablation -> {csv_path}")
    return records


async def run_critic_loop_evaluation() -> list[dict[str, Any]]:
    """Test ResearchGraph's evaluate_relevance -> refine_query self-correction loop."""
    print("\n" + "=" * 72)
    print("  [3/4] Self-Correction Critic Loop Evaluation")
    print("=" * 72)

    records: list[dict[str, Any]] = []
    for idx, query in enumerate(CRITIC_TEST_QUERIES, start=1):
        await ensure_groq_budget(min_tokens=4200)
        ArxivService._cached_search.cache_clear()
        print(f"[{idx}/{len(CRITIC_TEST_QUERIES)}] {query}")
        t0 = time.perf_counter()
        state = await ResearchGraph.run(
            raw_query=query,
            max_results=3,
            generate_pdf=False,
            generate_synthesis=False,
            db=None,
            max_iterations=2,
            diversify=False,
        )
        elapsed_s = time.perf_counter() - t0
        trace = state.get("execution_trace") or []
        refined = any(s.get("node") == "refine_query" for s in trace)
        iter1_fetch = next(
            (s.get("details", "") for s in trace if s.get("node") == "fetch_papers" and s.get("iteration") == 1),
            "",
        )
        iter2_fetch = next(
            (s.get("details", "") for s in trace if s.get("node") == "fetch_papers" and s.get("iteration") == 2),
            "",
        )
        papers = state.get("enriched_papers") or []
        records.append({
            "query": query,
            "latency_s": round(elapsed_s, 3),
            "iterations": state.get("iteration", 1),
            "refine_triggered": refined,
            "relevance_passed_final": bool(state.get("relevance_passed")),
            "critique_reason": state.get("critique_reason", ""),
            "papers_recovered": len(papers),
            "iter1_fetch": iter1_fetch,
            "iter2_fetch": iter2_fetch,
            "final_query": state.get("current_search_query", ""),
        })
        print(
            f"   -> iters={state.get('iteration')} | refined={refined} | "
            f"papers={len(papers)} | {elapsed_s:.2f}s"
        )

    csv_path = RESULTS_DIR / "critic_results.csv"
    _write_csv(csv_path, records)
    print(f"\nSaved critic loop results -> {csv_path}")
    return records


async def run_deep_dive_evaluation() -> list[dict[str, Any]]:
    """
    Compare Abstract Scan vs Full-PDF Deep Dive across landmark arXiv papers,
    and measure pypdf extraction + balanced 30/35/35 section slicing compression.
    """
    print("\n" + "=" * 72)
    print("  [4/4] Full-PDF Deep Dive Slicing & Richness Evaluation")
    print("=" * 72)

    records: list[dict[str, Any]] = []
    for idx, paper in enumerate(DEEP_DIVE_PAPERS, start=1):
        print(f"[{idx}/{len(DEEP_DIVE_PAPERS)}] {paper['arxiv_id']} — {paper['title']}")

        t_pdf0 = time.perf_counter()
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30.0),
            follow_redirects=True,
            headers={"User-Agent": "arXiv-GPT-Eval/2.0"},
        ) as client:
            resp = await client.get(paper["url"])
            pdf_bytes = resp.content

        if b"%PDF" not in pdf_bytes[:1024]:
            print(f"   -> skipped (non-PDF HTTP {resp.status_code} response)")
            continue

        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        raw_pages = len(reader.pages)
        full_raw_chunks = []
        for page in reader.pages:
            try:
                full_raw_chunks.append(page.extract_text() or "")
            except Exception:
                pass
        full_raw_text = "\n\n".join(full_raw_chunks)
        raw_chars = len(full_raw_text)
        raw_words = len(full_raw_text.split())

        extracted_slice = extract_text_from_pdf_bytes(
            pdf_bytes,
            max_pages=_MAX_EXTRACTED_PAGES,
            max_chars=_MAX_EXTRACTED_CHARS,
        )
        pdf_extract_s = time.perf_counter() - t_pdf0

        slice_chars = len(extracted_slice or "")
        slice_words = len((extracted_slice or "").split())
        pdf_reduction_pct = (
            ((raw_chars - slice_chars) / raw_chars) * 100 if raw_chars > 0 else 0.0
        )

        # Abstract Scan summary
        abs_paper = {
            "title": paper["title"],
            "authors": paper["authors"],
            "published": paper["published"],
            "category": paper["category"],
            "url": paper["url"],
            "summary": paper["abstract"],
        }
        await ensure_groq_budget(min_tokens=2000)
        t_abs0 = time.perf_counter()
        abs_summary = await SummarizerService.summarize_async(abs_paper)
        abs_llm_s = time.perf_counter() - t_abs0

        # Full-PDF Deep Dive summary (~5.5k tokens total)
        await ensure_groq_budget(min_tokens=6800)
        full_paper = {**abs_paper, "full_text": extracted_slice or ""}
        t_full0 = time.perf_counter()
        full_summary = await SummarizerService.summarize_deep_dive_async(full_paper)
        full_llm_s = time.perf_counter() - t_full0

        abs_val = validate_summary_record(abs_summary)
        full_val = validate_summary_record(full_summary)
        abs_bullets = (
            len(abs_summary.get("key_contributions") or [])
            + len(abs_summary.get("methods") or [])
            + len(abs_summary.get("results") or [])
        )
        full_bullets = (
            len(full_summary.get("key_contributions") or [])
            + len(full_summary.get("methods") or [])
            + len(full_summary.get("results") or [])
        )
        full_grounding = compute_numeric_grounding(
            f"{paper['abstract']}\n{full_raw_text}",
            full_summary,
        )
        abs_words = abs_val["total_words"]
        full_words = full_val["total_words"]
        word_gain_x = full_words / max(abs_words, 1)
        pdf_to_summary_cr = raw_words / max(full_words, 1)

        rec = {
            "arxiv_id": paper["arxiv_id"],
            "title": paper["title"],
            "pdf_pages": raw_pages,
            "raw_pdf_chars": raw_chars,
            "raw_pdf_words": raw_words,
            "sliced_chars": slice_chars,
            "sliced_words": slice_words,
            "pdf_budget_reduction_pct": round(pdf_reduction_pct, 1),
            "pdf_to_summary_compression_x": round(pdf_to_summary_cr, 2),
            "pdf_extract_s": round(pdf_extract_s, 3),
            "abs_llm_s": round(abs_llm_s, 3),
            "full_llm_s": round(full_llm_s, 3),
            "abs_non_fallback": abs_val["non_fallback"],
            "full_non_fallback": full_val["non_fallback"],
            "abs_words": abs_words,
            "full_words": full_words,
            "detail_gain_x": round(word_gain_x, 2),
            "abs_bullets": abs_bullets,
            "full_bullets": full_bullets,
            "full_checked_numbers": full_grounding["checked_numbers"],
            "full_grounded_numbers": full_grounding["grounded_numbers"],
            "full_grounding_rate": (
                round(full_grounding["grounding_rate"], 3)
                if full_grounding["grounding_rate"] is not None
                else ""
            ),
            "ungrounded_samples": "; ".join(full_grounding.get("ungrounded_samples") or []),
        }
        records.append(rec)

        fg_str = (
            f"{full_grounding['grounding_rate'] * 100:.0f}%"
            if full_grounding["grounding_rate"] is not None
            else "n/a"
        )
        print(
            f"   -> {raw_pages}pp | {raw_chars:,} -> {slice_chars:,} chars (-{pdf_reduction_pct:.1f}%) | "
            f"Abstract {abs_words}w ({abs_bullets} bullets) -> DeepDive {full_words}w ({full_bullets} bullets, {word_gain_x:.2f}x) | "
            f"PDF->Card={pdf_to_summary_cr:.1f}x | grounding={fg_str}"
        )

    csv_path = RESULTS_DIR / "deep_dive_results.csv"
    _write_csv(csv_path, records)
    print(f"\nSaved Deep Dive evaluation -> {csv_path}")
    return records


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    fieldnames = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


async def async_main(args: argparse.Namespace) -> None:
    meta = {
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "planner_model": settings.PLANNER_MODEL_NAME,
        "summary_model": settings.SUMMARY_MODEL_NAME,
        "synthesis_model": settings.SYNTHESIS_MODEL_NAME,
        "summary_prompt_version": settings.SUMMARY_PROMPT_VERSION,
        "groq_semaphore_cap": min(settings.MAX_CONCURRENT_LLM_CALLS, 3),
    }
    with open(RESULTS_DIR / "run_metadata.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    if not args.only or "main" in args.only:
        await run_20_query_evaluation(max_results=args.max_results)
    if not args.only or "ablation" in args.only:
        await run_parallel_ablation()
    if not args.only or "critic" in args.only:
        await run_critic_loop_evaluation()
    if not args.only or "deep_dive" in args.only:
        await run_deep_dive_evaluation()


def main() -> None:
    parser = argparse.ArgumentParser(description="arXiv-GPT AI Evaluation Suite")
    parser.add_argument("--max-results", type=int, default=3)
    parser.add_argument(
        "--only",
        nargs="+",
        choices=["main", "ablation", "critic", "deep_dive"],
        help="Run only selected evaluation sub-suites",
    )
    args = parser.parse_args()
    asyncio.run(async_main(args))


if __name__ == "__main__":
    main()
