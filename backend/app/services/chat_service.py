"""
Phase 5: Conversational Working Memory & Multi-Turn Research Q&A
================================================================
Enables interactive follow-up Q&A on any retrieved research paper collection:
  - Working memory: injects paper abstracts, summaries, and synthesis into context
  - Multi-turn conversation history persisted in PostgreSQL
  - Grounded answers with automatic citation extraction
  - Fallback resilience against LLM outages
"""

import asyncio
import logging
import re
import uuid
from typing import List, Optional, Tuple, Dict, Any
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from groq import AsyncGroq

from app.models.db_models import Search, ChatMessage, Paper, Summary
from app.core.config import settings

logger = logging.getLogger(__name__)

CHAT_MODEL = "openai/gpt-oss-120b"

_async_groq: Optional[AsyncGroq] = None


def _get_async_client() -> AsyncGroq:
    global _async_groq
    if _async_groq is None:
        _async_groq = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _async_groq


def _extract_citations(answer: str, papers: List[Dict[str, Any]]) -> List[str]:
    """Finds which papers from the active collection are cited in the assistant's answer."""
    found_citations = []
    lower_answer = answer.lower()

    for idx, p in enumerate(papers, start=1):
        title = p.get("title", "")
        short_title = title[:30].lower()
        authors = p.get("authors") or []
        first_author = authors[0].lower() if authors else ""
        citation_str = p.get("summary", {}).get("citation", "") if isinstance(p.get("summary"), dict) else ""

        # Check references like "[Paper 1]", "Paper 1", title, or author name
        if (
            f"paper {idx}" in lower_answer
            or f"paper [{idx}]" in lower_answer
            or f"[{idx}]" in answer
            or (short_title and short_title in lower_answer)
            or (first_author and len(first_author) > 3 and first_author in lower_answer)
        ):
            label = citation_str or f"{title[:40]}... ({p.get('published', 'arXiv')[:4]})"
            if label not in found_citations:
                found_citations.append(label)

    return found_citations


class ChatService:

    @staticmethod
    def get_search_or_404(
        db: Session,
        search_id: uuid.UUID,
        user_id: Optional[uuid.UUID] = None,
    ) -> Search:
        """Retrieves the Search session and validates user ownership when applicable."""
        search = db.scalar(select(Search).where(Search.id == search_id))
        if not search:
            raise HTTPException(status_code=404, detail="Search session not found.")

        # If search belongs to an authenticated user and a different user accesses it
        if search.user_id is not None and user_id is not None and search.user_id != user_id:
            raise HTTPException(status_code=403, detail="Not authorized to access this research session.")

        return search

    @staticmethod
    def get_chat_history(
        db: Session,
        search_id: uuid.UUID,
        user_id: Optional[uuid.UUID] = None,
    ) -> List[ChatMessage]:
        """Returns the conversation history for a search session ordered by created_at."""
        ChatService.get_search_or_404(db, search_id, user_id=user_id)
        stmt = (
            select(ChatMessage)
            .where(ChatMessage.search_id == search_id)
            .order_by(ChatMessage.created_at.asc())
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def _build_context_system_prompt(search: Search) -> str:
        """Constructs rich working memory prompt from search papers and synthesis."""
        lines = [
            "You are an elite academic AI research assistant.",
            "You are having a multi-turn conversation with a researcher about a specific collection of papers retrieved from arXiv.",
            f"\nORIGINAL RESEARCH TOPIC: '{search.query}'",
        ]

        # Add Synthesis Context if available
        if search.synthesis and isinstance(search.synthesis, dict):
            s = search.synthesis
            lines.append("\n=== EXECUTIVE META-REVIEW & SYNTHESIS ===")
            if s.get("executive_summary"):
                lines.append(f"Landscape Summary: {s['executive_summary']}")
            if s.get("consensus"):
                lines.append("Consensus: " + "; ".join(s["consensus"]))
            if s.get("contrasts"):
                lines.append("Trade-offs: " + "; ".join(s["contrasts"]))
            if s.get("open_gaps"):
                lines.append("Open Gaps: " + "; ".join(s["open_gaps"]))

        # Add Detailed Papers Context
        lines.append("\n=== RETRIEVED PAPERS IN WORKING MEMORY ===")
        for sp in search.search_papers:
            p = sp.paper
            summary_dict = {}
            if p.summaries:
                summary_dict = {
                    "tldr": p.summaries[0].tldr,
                    "methods": p.summaries[0].methods,
                    "results": p.summaries[0].results,
                    "why_it_matters": p.summaries[0].why_it_matters,
                    "citation": p.summaries[0].citation,
                }

            lines.append(f"\n--- Paper [{sp.rank}]: {p.title} ---")
            lines.append(f"Authors: {', '.join(p.authors) if p.authors else 'Unknown'}")
            lines.append(f"Published: {p.published or 'N/A'} | Category: {p.category or 'N/A'}")
            lines.append(f"URL: {p.url}")
            if summary_dict.get("tldr"):
                lines.append(f"TL;DR: {summary_dict['tldr']}")
            if summary_dict.get("methods"):
                lines.append(f"Methods: {'; '.join(summary_dict['methods'])}")
            if summary_dict.get("results"):
                lines.append(f"Results: {'; '.join(summary_dict['results'])}")
            if summary_dict.get("why_it_matters"):
                lines.append(f"Why it matters: {summary_dict['why_it_matters']}")
            if p.abstract:
                lines.append(f"Abstract Excerpt: {p.abstract[:400]}...")

        lines.append(
            "\nINSTRUCTIONS:\n"
            "1. Answer questions accurately, strictly grounded in the retrieved papers above.\n"
            "2. Always cite specific papers (e.g. '[Paper 1: Title]' or 'Author et al., Year').\n"
            "3. If the user asks for comparisons, contrast the methods, architectures, and benchmarks directly.\n"
            "4. If the papers in memory do not contain enough information to answer, state so honestly.\n"
            "5. Keep responses concise, well-structured, and suitable for active scientific research."
        )

        return "\n".join(lines)

    @staticmethod
    async def ask_question_async(
        db: Session,
        search_id: uuid.UUID,
        user_message: str,
        user_id: Optional[uuid.UUID] = None,
    ) -> ChatMessage:
        """
        Executes a follow-up Q&A turn with working memory and persists both messages.
        """
        search = ChatService.get_search_or_404(db, search_id, user_id=user_id)

        # 1. Save User Message
        user_msg_record = ChatMessage(
            search_id=search.id,
            role="user",
            content=user_message.strip(),
            citations=[],
        )
        db.add(user_msg_record)
        db.flush()

        # 2. Build Memory Context and Chat History
        system_prompt = ChatService._build_context_system_prompt(search)

        # Fetch last 8 messages for multi-turn history context
        past_messages = list(
            db.scalars(
                select(ChatMessage)
                .where(ChatMessage.search_id == search.id, ChatMessage.id != user_msg_record.id)
                .order_by(ChatMessage.created_at.desc())
                .limit(8)
            ).all()
        )
        past_messages.reverse()

        llm_messages = [{"role": "system", "content": system_prompt}]
        for m in past_messages:
            llm_messages.append({"role": m.role, "content": m.content})
        llm_messages.append({"role": "user", "content": user_message.strip()})

        # 3. Call Groq LLM
        client = _get_async_client()
        assistant_content = ""
        citations: List[str] = []

        try:
            response = await client.chat.completions.create(
                model=CHAT_MODEL,
                messages=llm_messages,
                temperature=0.2,
                max_tokens=1000,
            )
            assistant_content = response.choices[0].message.content.strip()

            # Prepare paper dictionary list for citation matcher
            papers_data = []
            for sp in search.search_papers:
                p = sp.paper
                cit = p.summaries[0].citation if p.summaries else ""
                papers_data.append({
                    "title": p.title,
                    "authors": p.authors,
                    "published": p.published,
                    "summary": {"citation": cit},
                })

            citations = _extract_citations(assistant_content, papers_data)

        except Exception as exc:
            logger.error("Chat LLM invocation failed (%s); providing safe fallback response.", exc)
            # Fallback when LLM API is unavailable
            paper_titles = [sp.paper.title for sp in search.search_papers[:2]]
            title_str = ", ".join(f"'{t}'" for t in paper_titles) if paper_titles else "the retrieved works"
            assistant_content = (
                f"Based on the working memory for '{search.query}', the collection includes {title_str}. "
                f"Your question '{user_message}' directly pertains to these contributions. "
                "(Live LLM connection was temporarily unavailable; please retry shortly.)"
            )
            citations = paper_titles[:2]

        # 4. Save Assistant Message
        assistant_record = ChatMessage(
            search_id=search.id,
            role="assistant",
            content=assistant_content,
            citations=citations,
        )
        db.add(assistant_record)
        db.commit()
        db.refresh(assistant_record)

        logger.info("Recorded Q&A turn for search_id=%s (citations=%d)", search.id, len(citations))
        return assistant_record
