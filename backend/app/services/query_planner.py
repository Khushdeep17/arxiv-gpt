"""
Autonomous Query Planner & Research Critic
===========================================
Employs an LLM call (`qwen/qwen3.8-27b` via Groq, ~200-500 ms) that
autonomously decomposes any free-text query into a structured arXiv search plan,
evaluates retrieval relevance as a critic, and executes query relaxation.

Output contract
---------------
{
  "arxiv_categories": ["cs.CL", "cs.AI"],          # 1-4 primary arXiv cats
  "search_terms":     ["RLHF", "reward modeling"],  # 1-4 precise search phrases
  "intent":           "comparative_analysis"         # one of the INTENT_VALUES below
}

Fallback
--------
If the LLM call fails (network, quota, bad JSON) the planner transparently
returns a minimal plan built from the original query so the system stays online.
"""

import asyncio
import json
import logging
import os
import re
from typing import TypedDict

from groq import AsyncGroq, Groq
from app.core.config import settings
from app.services.groq_errors import log_groq_failure

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
PLANNER_MODEL = settings.PLANNER_MODEL_NAME   # Fast + reliable structured output; ideal for routing

INTENT_VALUES = (
    "overview",              # broad survey of a topic
    "comparative_analysis",  # comparing methods / models
    "implementation",        # how-to / code-level
    "latest_research",       # newest papers in an area
    "specific_paper",        # user wants one exact paper
)

SYSTEM_PROMPT = """\
You are an expert arXiv search query planner.
Your ONLY job: convert a user's research question into a structured arXiv search plan.

Rules:
- Return ONLY valid JSON — no markdown fences, no prose, no explanation.
- "arxiv_categories": 1-4 strings from the official arXiv taxonomy \
(e.g. cs.AI, cs.CL, cs.CV, cs.LG, cs.RO, cs.SD, eess.AS, stat.ML, math.OC, q-bio.NC).
- "search_terms": 1-4 short, precise search phrases that arXiv full-text search handles well. \
Prefer established abbreviations (RLHF, ViT, GAN) alongside expanded forms.
- "intent": exactly one of: overview | comparative_analysis | implementation | \
latest_research | specific_paper
- Never invent categories. If unsure, default to cs.AI.

Output schema (no extra keys):
{
  "arxiv_categories": ["cs.CL"],
  "search_terms": ["retrieval augmented generation", "RAG"],
  "intent": "overview"
}
"""

REFINER_SYSTEM_PROMPT = """\
You are an expert arXiv search query refiner and optimizer.
A previous arXiv boolean query failed to yield satisfactory or relevant results.
Your job is to produce a relaxed, refined arXiv query string that broadens the search without losing the core intent.

Rules:
- Remove overly strict exact-phrase quotes if they caused zero results.
- Broaden arXiv categories to related domains (e.g. cs.AI, cs.LG, cs.CV, cs.CL, stat.ML).
- Return ONLY the raw arXiv boolean query string (e.g., (reinforcement learning OR RL) AND (cat:cs.LG OR cat:cs.AI)) — no markdown, no quotes around the whole response.
"""

# ---------------------------------------------------------------------------
# TypedDict for type-safety throughout the codebase
# ---------------------------------------------------------------------------
class QueryPlan(TypedDict):
    arxiv_categories: list[str]
    search_terms: list[str]
    intent: str


# ---------------------------------------------------------------------------
# Shared client singletons (created lazily, once per process)
# ---------------------------------------------------------------------------
_async_client: AsyncGroq | None = None
_sync_client: Groq | None = None


def _get_async_client() -> AsyncGroq:
    global _async_client
    if _async_client is None:
        _async_client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _async_client


def _get_sync_client() -> Groq:
    global _sync_client
    if _sync_client is None:
        _sync_client = Groq(api_key=settings.GROQ_API_KEY)
    return _sync_client


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def _extract_plan_json(raw: str) -> QueryPlan:
    """Extract and parse the JSON plan, resilient to markdown fences and outer commentary."""
    if not raw or not raw.strip():
        raise ValueError("Empty response received from LLM")
    match = re.search(r"\{[\s\S]*\}", raw)
    cleaned = match.group(0) if match else raw.strip()
    data = json.loads(cleaned)

    # Validate required keys exist and have the right types
    categories = [str(c) for c in data.get("arxiv_categories", [])][:4]
    terms = [str(t) for t in data.get("search_terms", [])][:4]
    intent = str(data.get("intent", "overview"))
    if intent not in INTENT_VALUES:
        intent = "overview"

    return QueryPlan(
        arxiv_categories=categories or ["cs.AI"],
        search_terms=terms,
        intent=intent,
    )


def _fallback_plan(query: str) -> QueryPlan:
    """Minimal safe plan when the LLM call is unavailable."""
    return QueryPlan(
        arxiv_categories=["cs.AI"],
        search_terms=[query],
        intent="overview",
    )


def plan_to_arxiv_query(plan: QueryPlan) -> str:
    """
    Converts a QueryPlan → arXiv boolean query string.
    Limits to top 2 search terms and top 2 categories to prevent arXiv Lucene query complexity timeouts.
    """
    terms = plan.get("search_terms", [])[:2]
    cats = plan.get("arxiv_categories", [])[:2]

    term_parts = " OR ".join(f'"{t}"' for t in terms)
    cat_parts  = " OR ".join(f"cat:{c}" for c in cats)

    if term_parts and cat_parts:
        return f"({term_parts}) AND ({cat_parts})"
    if term_parts:
        return term_parts
    return cat_parts or "cs.AI"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
class QueryPlanner:
    """
    Two entry points matching the dual sync/async pattern used elsewhere:
      • plan_async(query)  — awaitable; used by ResearchAgent.run_async()
      • plan(query)        — sync shim; used by legacy/test code
    """

    @staticmethod
    async def plan_async(query: str) -> QueryPlan:
        """
        Calls PLANNER_MODEL (default: qwen/qwen3.8-27b) asynchronously.
        Returns a QueryPlan dict; never raises — falls back gracefully.
        """
        try:
            client = _get_async_client()
            response = await client.chat.completions.create(
                model=PLANNER_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user",   "content": query},
                ],
                temperature=0.0,   # deterministic routing
                max_tokens=256,    # plan is tiny; cap tokens for speed
            )
            raw = response.choices[0].message.content.strip()
            plan = _extract_plan_json(raw)
            logger.info(
                "QueryPlanner: '%s' -> cats=%s terms=%s intent=%s",
                query[:60], plan["arxiv_categories"],
                plan["search_terms"], plan["intent"],
            )
            return plan
        except Exception as exc:
            log_groq_failure(
                logger,
                "QueryPlanner.plan_async",
                exc,
                "Using fallback query plan.",
                final=False,
            )
            return _fallback_plan(query)

    @staticmethod
    def plan(query: str) -> QueryPlan:
        """Sync wrapper — runs plan_async in a new event loop or thread."""
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    return pool.submit(asyncio.run, QueryPlanner.plan_async(query)).result()
            return loop.run_until_complete(QueryPlanner.plan_async(query))
        except RuntimeError:
            return asyncio.run(QueryPlanner.plan_async(query))

    @staticmethod
    async def evaluate_relevance_async(raw_query: str, papers: list[dict]) -> tuple[bool, str]:
        """
        Critic / Evaluator node:
        Evaluates whether retrieved papers address the raw_query sufficiently.
        Returns (passed: bool, reason: str).
        """
        if not papers:
            return False, "Zero papers retrieved. Search query was likely over-constrained."

        raw_terms = set(re.findall(r"\w+", raw_query.lower()))
        stopwords = {"a", "an", "the", "in", "on", "of", "for", "and", "or", "to", "with", "is", "are", "what", "how"}
        meaningful_terms = raw_terms - stopwords

        if not meaningful_terms:
            return True, "Broad query; accepted retrieved papers."

        combined_text = " ".join(
            (p.get("title", "") + " " + p.get("summary", "")).lower()
            for p in papers[:2]
        )

        match_count = sum(1 for term in meaningful_terms if term in combined_text)
        if match_count >= 1 or len(meaningful_terms) <= 1:
            return True, f"Keyword alignment confirmed ({match_count}/{len(meaningful_terms)} terms matched)."

        try:
            client = _get_async_client()
            sample_titles = "; ".join(f"'{p.get('title', '')}'" for p in papers[:3])
            eval_prompt = (
                f"User research question: '{raw_query}'\n"
                f"Retrieved paper titles: {sample_titles}\n"
                f"Are these papers relevant? Return ONLY JSON: {{\"relevant\": true, \"reason\": \"brief explanation\"}}"
            )
            response = await client.chat.completions.create(
                model=PLANNER_MODEL,
                messages=[{"role": "user", "content": eval_prompt}],
                temperature=0.0,
                max_tokens=64,
            )
            raw = response.choices[0].message.content.strip()
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
                return bool(data.get("relevant", True)), str(data.get("reason", "LLM relevance verified."))
        except Exception as exc:
            log_groq_failure(
                logger,
                "QueryPlanner.evaluate_relevance_async",
                exc,
                "Accepting relevance via fallback heuristic.",
                final=False,
            )

        return True, "Relevance accepted via fallback heuristic."

    @staticmethod
    async def refine_query_async(raw_query: str, failed_query: str, critique_reason: str) -> str:
        """
        Self-Correction refinement node:
        Generates a broadened / relaxed arXiv query string based on failure critique.
        """
        try:
            client = _get_async_client()
            user_msg = (
                f"Original research topic: {raw_query}\n"
                f"Failed query: {failed_query}\n"
                f"Failure reason: {critique_reason}\n"
                f"Output the new relaxed arXiv query string:"
            )
            response = await client.chat.completions.create(
                model=PLANNER_MODEL,
                messages=[
                    {"role": "system", "content": REFINER_SYSTEM_PROMPT},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0.1,
                max_tokens=150,
            )
            refined = response.choices[0].message.content.strip().strip('"').strip("'")
            if refined and len(refined) >= 3:
                logger.info("QueryPlanner self-correction: '%s' -> '%s'", failed_query[:50], refined[:80])
                return refined
        except Exception as exc:
            log_groq_failure(
                logger,
                "QueryPlanner.refine_query_async",
                exc,
                "Using heuristic query relaxation.",
                final=False,
            )

        relaxed = raw_query.replace('"', '').replace("'", "").strip()
        return f"({relaxed}) AND (cat:cs.AI OR cat:cs.LG)"
