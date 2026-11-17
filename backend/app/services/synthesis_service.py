"""
Phase 3: Cross-Document Synthesis ("Meta-Reviewer Agent")
==========================================================
Takes a set of retrieved and summarized research papers and performs
cross-document reasoning to generate an executive synthesis:
  - Executive Summary: Broad landscape and problem formulation
  - Consensus & Key Findings: Areas of agreement and shared conclusions
  - Contrasts & Trade-offs: Methodological divergences, compute vs accuracy, benchmark differences
  - Open Research Gaps: Unresolved questions and future research directions

Output contract
---------------
{
  "executive_summary": "...",
  "consensus": ["point 1", "point 2"],
  "contrasts": ["point 1", "point 2"],
  "open_gaps": ["point 1", "point 2"]
}
"""

import asyncio
import json
import logging
import re
from typing import TypedDict, Optional, List

from groq import AsyncGroq, Groq
from app.core.config import settings

logger = logging.getLogger(__name__)


class SynthesisResult(TypedDict):
    executive_summary: str
    consensus: List[str]
    contrasts: List[str]
    open_gaps: List[str]


SYNTHESIS_SYSTEM_PROMPT = """\
You are an elite AI research scientist and meta-reviewer synthesizing academic literature.
You will be provided with a research topic/query and a set of analyzed arXiv papers (including their TL;DRs, methods, and key findings).

Your objective is to conduct a CROSS-DOCUMENT COMPARATIVE SYNTHESIS across these papers.
Do NOT simply repeat each paper one by one. You must analyze relationships, contrast methodologies, and identify consensus.

Rules:
- Return ONLY valid JSON — no markdown fences, no explanatory text.
- Follow this exact schema:
{
  "executive_summary": "2-3 dense, authoritative sentences summarizing the collective state of the research for this query.",
  "consensus": [
    "1-3 concrete bullet points detailing where the papers agree, shared empirical findings, or converging architectural paradigms."
  ],
  "contrasts": [
    "1-3 concrete bullet points highlighting key trade-offs, methodological divergences (e.g. latency vs accuracy, parameter scaling vs efficiency), or conflicting results."
  ],
  "open_gaps": [
    "1-3 concrete bullet points identifying unresolved research questions, shared limitations, or critical next frontiers."
  ]
}
"""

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


def _extract_synthesis_json(raw: str) -> SynthesisResult:
    """Extract JSON from potential markdown formatting and enforce field types."""
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise ValueError("No JSON object found in synthesis response")

    data = json.loads(match.group(0))

    exec_summary = str(data.get("executive_summary", "")).strip()
    consensus = [str(x).strip() for x in data.get("consensus", []) if str(x).strip()]
    contrasts = [str(x).strip() for x in data.get("contrasts", []) if str(x).strip()]
    open_gaps = [str(x).strip() for x in data.get("open_gaps", []) if str(x).strip()]

    if not exec_summary:
        raise ValueError("Synthesis missing executive_summary")

    return SynthesisResult(
        executive_summary=exec_summary,
        consensus=consensus or ["Shared foundational methodology across the analyzed papers."],
        contrasts=contrasts or ["Divergent design trade-offs between computational overhead and empirical accuracy."],
        open_gaps=open_gaps or ["Long-term generalization and scaling benchmarks remain to be investigated."],
    )


def _fallback_synthesis(papers: list, query: str) -> SynthesisResult:
    """Minimal, reliable fallback synthesis when the LLM call is unavailable."""
    if not papers:
        return SynthesisResult(
            executive_summary=f"No papers available to synthesize for query: '{query}'.",
            consensus=[],
            contrasts=[],
            open_gaps=[],
        )

    titles = [p.get("title", "Untitled") for p in papers[:3]]
    first_summary = papers[0].get("summary", {}) if isinstance(papers[0].get("summary"), dict) else {}
    tldr = first_summary.get("tldr", "") or papers[0].get("summary", "")[:200]

    title_list_str = ", ".join(f"'{t}'" for t in titles)

    return SynthesisResult(
        executive_summary=(
            f"Cross-paper analysis for '{query}' across {len(papers)} retrieved works ({title_list_str}). "
            f"Primary focus centers on: {tldr}"
        ),
        consensus=[
            f"Common exploration of advanced techniques in {papers[0].get('category', 'computer science')}."
        ],
        contrasts=[
            f"Comparative trade-offs between approaches highlighted in {titles[0]} and contemporary alternatives."
            if len(titles) > 1
            else "Trade-offs between model complexity, inference speed, and empirical benchmark scores."
        ],
        open_gaps=[
            "Further empirical evaluation on out-of-domain benchmarks, real-world latency, and robustness."
        ],
    )


def _format_papers_for_prompt(papers: list, query: str) -> str:
    """Format paper summaries into a concise context block for the meta-reviewer."""
    lines = [f"RESEARCH TOPIC / USER QUERY: {query}\n"]
    lines.append(f"ANALYZED PAPERS ({len(papers)} total):")

    for idx, p in enumerate(papers, start=1):
        summary = p.get("summary", {}) if isinstance(p.get("summary"), dict) else {}
        lines.append(f"\n--- Paper {idx}: {p.get('title', 'Untitled')} ---")
        lines.append(f"Authors: {', '.join(p.get('authors', []))}")
        lines.append(f"Published: {p.get('published', 'N/A')} | Category: {p.get('category', 'N/A')}")
        if summary.get("tldr"):
            lines.append(f"TL;DR: {summary['tldr']}")
        if summary.get("methods"):
            lines.append(f"Methods: {'; '.join(summary['methods'])}")
        if summary.get("results"):
            lines.append(f"Results: {'; '.join(summary['results'])}")
        if summary.get("why_it_matters"):
            lines.append(f"Why it matters: {summary['why_it_matters']}")

    return "\n".join(lines)


class SynthesisService:
    """
    Cross-document synthesis engine.
    Produces comparative meta-review from analyzed papers.
    """

    @staticmethod
    async def synthesize_async(papers: list, query: str) -> Optional[SynthesisResult]:
        """
        Asynchronously generates a cross-document synthesis.
        Returns None if papers list is empty.
        """
        if not papers:
            return None

        client = _get_async_client()
        prompt_content = _format_papers_for_prompt(papers, query)

        try:
            model_name = settings.SYNTHESIS_MODEL_NAME
            response = await client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": SYNTHESIS_SYSTEM_PROMPT},
                    {"role": "user", "content": prompt_content},
                ],
                temperature=0.2,
                max_tokens=1000,
            )
            raw = response.choices[0].message.content.strip()
            synthesis = _extract_synthesis_json(raw)
            logger.info("Successfully generated cross-document synthesis for query='%s'", query[:60])
            return synthesis

        except Exception as exc:
            logger.warning("Synthesis LLM call failed (%s); using resilient fallback synthesis.", exc)
            return _fallback_synthesis(papers, query)

    @staticmethod
    def synthesize(papers: list, query: str) -> Optional[SynthesisResult]:
        """
        Synchronous wrapper for cross-document synthesis.
        """
        if not papers:
            return None

        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                import concurrent.futures
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    return pool.submit(asyncio.run, SynthesisService.synthesize_async(papers, query)).result()
            return loop.run_until_complete(SynthesisService.synthesize_async(papers, query))
        except RuntimeError:
            return asyncio.run(SynthesisService.synthesize_async(papers, query))
