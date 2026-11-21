"""
Phase 4: Agentic State Machine & Research Graph
================================================
Implements an asynchronous cyclic graph pattern with dynamic self-correction:
  - Typed state container (AgentState)
  - Evaluator-Optimizer loop:
      Plan Query -> Ingest Papers -> Evaluate Relevance (Critic) ->
      [If 0 papers or off-topic AND iteration < max_iterations] ->
          Self-Correction Refinement Node -> Loop back to Ingest
      [Else] ->
          Parallel Summarization (Gather) ->
          Cross-Document Meta-Synthesis ->
          Persist & Return
  - Immutable execution trace for production observability
"""

import asyncio
import logging
import time
import uuid
from typing import TypedDict, Optional, List, Dict, Any
from sqlalchemy.orm import Session

from app.services.arxiv_service import ArxivService
from app.services.query_planner import QueryPlanner, QueryPlan, plan_to_arxiv_query
from app.services.summarizer_service import SummarizerService
from app.services.synthesis_service import SynthesisService
from app.services.pdf_service import PDFService
from app.services.persistence_service import PersistenceService
from app.core.config import settings

logger = logging.getLogger(__name__)

# Concurrency semaphore for Groq calls (bounds simultaneous out-flight LLM calls)
_GROQ_SEMAPHORE = asyncio.Semaphore(settings.MAX_CONCURRENT_LLM_CALLS)


class TraceStep(TypedDict):
    node: str
    iteration: int
    status: str
    details: str
    duration_ms: float


class AgentState(TypedDict):
    raw_query: str
    max_results: int
    generate_pdf: bool
    generate_synthesis: bool
    user_id: Optional[uuid.UUID]
    search_id: Optional[uuid.UUID]  # Phase 5: DB Search Session ID
    iteration: int
    max_iterations: int
    current_search_query: str
    query_plan: Optional[QueryPlan]
    papers: List[Dict[str, Any]]
    relevance_passed: bool
    critique_reason: Optional[str]
    enriched_papers: List[Dict[str, Any]]
    synthesis: Optional[Dict[str, Any]]
    pdf_filename: Optional[str]
    execution_trace: List[TraceStep]


async def _summarize_with_cache(paper: dict, db: Optional[Session]) -> dict:
    """Summarizes a single paper with database cache check and semaphore guard."""
    if db is not None:
        try:
            db_paper = PersistenceService.find_paper(
                db,
                url=paper.get("url", ""),
                arxiv_id=paper.get("arxiv_id"),
            )
            if db_paper is not None:
                cached = PersistenceService.get_cached_summary(
                    db=db,
                    paper_id=db_paper.id,
                    model_name=settings.SUMMARY_MODEL_NAME,
                    prompt_version=settings.SUMMARY_PROMPT_VERSION,
                )
                if cached is not None:
                    return {
                        "tldr": cached.tldr,
                        "key_contributions": cached.key_contributions,
                        "methods": cached.methods,
                        "results": cached.results,
                        "why_it_matters": cached.why_it_matters,
                        "citation": cached.citation,
                    }
        except Exception as exc:
            logger.warning("Cache lookup failed: %s", exc)

    async with _GROQ_SEMAPHORE:
        return await SummarizerService.summarize_async(paper)


class ResearchGraph:
    """
    Executes the autonomous agentic state machine for arXiv research.
    """

    @staticmethod
    def _record_trace(state: AgentState, node: str, status: str, details: str, start_time: float):
        elapsed_ms = round((time.perf_counter() - start_time) * 1000, 2)
        iter_num = state.get("iteration", 1)
        step: TraceStep = {
            "node": node,
            "iteration": iter_num,
            "status": status,
            "details": details,
            "duration_ms": elapsed_ms,
        }
        state.setdefault("execution_trace", []).append(step)
        logger.info("Graph [%s] (iter %d): %s (took %0.1fms)", node, iter_num, details, elapsed_ms)

    @classmethod
    async def plan_query_node(cls, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        plan = await QueryPlanner.plan_async(state["raw_query"])
        state["query_plan"] = plan
        optimized = plan_to_arxiv_query(plan)
        state["current_search_query"] = optimized
        cls._record_trace(
            state,
            node="plan_query",
            status="completed",
            details=f"Planned categories: {plan['arxiv_categories']}; query: '{optimized[:60]}'",
            start_time=t0,
        )
        return state

    @classmethod
    async def fetch_papers_node(cls, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        try:
            papers, oq = await ArxivService.fetch_papers_async(
                state["current_search_query"],
                state["max_results"],
            )
            state["papers"] = papers
            if oq:
                state["current_search_query"] = oq
            cls._record_trace(
                state,
                node="fetch_papers",
                status="completed",
                details=f"Retrieved {len(papers)} candidate papers for query '{state['current_search_query'][:50]}'",
                start_time=t0,
            )
        except Exception as exc:
            state["papers"] = []
            cls._record_trace(
                state,
                node="fetch_papers",
                status="error",
                details=f"Fetch failed with error: {exc}",
                start_time=t0,
            )
        return state

    @classmethod
    async def evaluate_relevance_node(cls, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        passed, reason = await QueryPlanner.evaluate_relevance_async(
            raw_query=state["raw_query"],
            papers=state["papers"],
        )
        state["relevance_passed"] = passed
        state["critique_reason"] = reason
        status_label = "passed" if passed else "refinement_needed"
        cls._record_trace(
            state,
            node="evaluate_relevance",
            status=status_label,
            details=f"Critic evaluated {len(state['papers'])} papers: {reason}",
            start_time=t0,
        )
        return state

    @classmethod
    async def refine_query_node(cls, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        state["iteration"] += 1
        new_query = await QueryPlanner.refine_query_async(
            raw_query=state["raw_query"],
            failed_query=state["current_search_query"],
            critique_reason=state["critique_reason"] or "Zero or insufficient papers",
        )
        state["current_search_query"] = new_query
        cls._record_trace(
            state,
            node="refine_query",
            status="retrying",
            details=f"Loosened constraints -> new query: '{new_query[:60]}'",
            start_time=t0,
        )
        return state

    @classmethod
    async def summarize_papers_node(cls, state: AgentState, db: Optional[Session]) -> AgentState:
        t0 = time.perf_counter()
        papers = state["papers"]
        if not papers:
            state["enriched_papers"] = []
            cls._record_trace(
                state,
                node="parallel_summarize",
                status="skipped",
                details="No papers to summarize",
                start_time=t0,
            )
            return state

        raw_summaries = await asyncio.gather(
            *[_summarize_with_cache(p, db) for p in papers],
            return_exceptions=True,
        )

        summaries = []
        for p, s in zip(papers, raw_summaries):
            if isinstance(s, Exception):
                logger.error("Paper summarization failed for '%s': %s", p.get("title", "")[:40], s)
                first_author = p["authors"][0] if p.get("authors") else "Unknown"
                year = p.get("published", "????")[:4]
                summaries.append({
                    "tldr": p.get("summary", "")[:300],
                    "key_contributions": [],
                    "methods": [],
                    "results": [],
                    "why_it_matters": "See paper.",
                    "citation": f"{first_author} et al., {year}",
                })
            else:
                summaries.append(s)

        state["enriched_papers"] = [
            {
                "title": p["title"],
                "authors": p["authors"],
                "published": p["published"],
                "category": p["category"],
                "url": p["url"],
                "summary": s,
            }
            for p, s in zip(papers, summaries)
        ]
        cls._record_trace(
            state,
            node="parallel_summarize",
            status="completed",
            details=f"Concurrently summarized {len(papers)} papers via asyncio.gather pool",
            start_time=t0,
        )
        return state

    @classmethod
    async def cross_synthesis_node(cls, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        if not state["enriched_papers"]:
            state["synthesis"] = None
            return state

        synthesis = await SynthesisService.synthesize_async(
            state["enriched_papers"],
            state["raw_query"],
        )
        state["synthesis"] = synthesis
        cls._record_trace(
            state,
            node="cross_synthesis",
            status="completed",
            details="Generated multi-paper executive consensus & trade-off synthesis",
            start_time=t0,
        )
        return state

    @classmethod
    def persist_and_export_node(cls, state: AgentState, db: Optional[Session]) -> AgentState:
        t0 = time.perf_counter()
        # 1. PDF Generation
        if state["generate_pdf"] and state["enriched_papers"]:
            pdf = PDFService.generate(
                papers=state["enriched_papers"],
                query=state["raw_query"],
                synthesis=state["synthesis"],
            )
            state["pdf_filename"] = pdf
        else:
            state["pdf_filename"] = None

        # 2. Database Persistence (Strictly for authenticated users; guest mode is 100% ephemeral/anonymous)
        if db is not None and state.get("user_id") is not None:
            try:
                search_record = PersistenceService.record_search(
                    db=db,
                    query=state["raw_query"],
                    max_results=state["max_results"],
                    enriched_papers=state["enriched_papers"],
                    pdf_filename=state["pdf_filename"],
                    optimized_query=state["current_search_query"],
                    synthesis=state["synthesis"],
                    user_id=state["user_id"],
                )
                if search_record:
                    state["search_id"] = search_record.id
            except Exception as exc:
                logger.error("Failed to record search in state machine: %s", exc)
        else:
            state["search_id"] = None

        cls._record_trace(
            state,
            node="persist_and_export",
            status="completed",
            details=f"Persisted search (id={state.get('search_id')}); PDF: {state['pdf_filename']}",
            start_time=t0,
        )
        return state

    @classmethod
    async def run(
        cls,
        raw_query: str,
        max_results: int = 3,
        generate_pdf: bool = False,
        generate_synthesis: bool = False,
        db: Optional[Session] = None,
        user_id: Optional[uuid.UUID] = None,
        max_iterations: int = 2,
        on_stage: Optional[Any] = None,
    ) -> AgentState:
        """
        Executes the state machine graph to completion.
        """
        state: AgentState = {
            "raw_query": raw_query,
            "max_results": max_results,
            "generate_pdf": generate_pdf,
            "generate_synthesis": generate_synthesis,
            "user_id": user_id,
            "search_id": None,
            "iteration": 1,
            "max_iterations": max_iterations,
            "current_search_query": raw_query,
            "query_plan": None,
            "papers": [],
            "relevance_passed": False,
            "critique_reason": None,
            "enriched_papers": [],
            "synthesis": None,
            "pdf_filename": None,
            "execution_trace": [],
        }

        # Step 1: Initial Query Planning
        if on_stage:
            await on_stage("PLANNING", 15, "Analyzing query intent & arXiv taxonomy...")
        state = await cls.plan_query_node(state)

        # Step 2: Cyclic Evaluator-Optimizer loop
        while True:
            if on_stage:
                await on_stage("FETCHING", 35, f"Fetching papers from arXiv (iteration {state['iteration']})...")
            state = await cls.fetch_papers_node(state)
            if on_stage:
                await on_stage("EVALUATING", 50, "Evaluating paper relevance against research query...")
            state = await cls.evaluate_relevance_node(state)

            # Conditional Edge: should we refine or proceed?
            if state["relevance_passed"] or state["iteration"] >= state["max_iterations"]:
                break

            # Self-Correction: refine query and loop back
            if on_stage:
                await on_stage("REFINING", 45, "Critic detected low relevance; refining search parameters...")
            state = await cls.refine_query_node(state)

        # Step 3: Parallel Summarization
        if on_stage:
            paper_count = len(state.get("papers", []))
            await on_stage("SUMMARIZING", 65, f"Concurrently summarizing {paper_count} papers with Groq...")
        state = await cls.summarize_papers_node(state, db)

        # Step 4: Cross-Document Synthesis (Executed only when explicitly requested by user)
        if state.get("generate_synthesis", False):
            if on_stage:
                await on_stage("SYNTHESIZING", 85, "Synthesizing cross-paper meta-analysis & comparative insights...")
            state = await cls.cross_synthesis_node(state)
        else:
            state["synthesis"] = None

        # Step 5: Export & Persistence
        if on_stage:
            await on_stage("PERSISTING", 95, "Storing paper summaries & caching query results...")
        state = cls.persist_and_export_node(state, db)

        return state
