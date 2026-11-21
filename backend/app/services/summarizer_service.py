import asyncio
import json
import logging
import re
from typing import Optional

from groq import AsyncGroq, Groq
from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Native string prompt template (zero LangChain dependencies)
# ---------------------------------------------------------------------------
SUMMARIZER_PROMPT = """You summarize research papers for a dashboard that users scan in under 30 seconds.
Return ONLY valid JSON. Keep every field concise and easy to scan.
Focus on the main contribution, core methodology, and headline findings.
Do not rewrite the abstract or include unnecessary implementation details.
Use short bullet points and do not invent information.

Schema:
{{
  "tldr": "1 concise sentence",
  "key_contributions": ["1-3 concise bullets"],
  "methods": ["1-3 concise bullets"],
  "results": ["1-3 concise bullets"],
  "why_it_matters": "1 concise sentence",
  "citation": "Surname et al., YEAR"
}}

Title: {title}
Authors: {authors}
Published: {published}

Abstract:
{abstract}
"""

# ---------------------------------------------------------------------------
# Reusable Singleton Groq Clients (Connection pooling & low memory footprint)
# ---------------------------------------------------------------------------
_async_groq_client: Optional[AsyncGroq] = None
_sync_groq_client: Optional[Groq] = None


def _get_async_client() -> AsyncGroq:
    """Lazily initialise shared AsyncGroq client."""
    global _async_groq_client
    if _async_groq_client is None:
        _async_groq_client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _async_groq_client


def _get_sync_client() -> Groq:
    """Lazily initialise shared sync Groq client."""
    global _sync_groq_client
    if _sync_groq_client is None:
        _sync_groq_client = Groq(api_key=settings.GROQ_API_KEY)
    return _sync_groq_client


def extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group())
    raise ValueError("No JSON found in LLM response")


def _fallback_summary(paper: dict) -> dict:
    """Minimal safe fallback when the LLM call fails."""
    first_author = paper["authors"][0] if paper.get("authors") else "Unknown"
    year = paper.get("published", "????")[:4]
    return {
        "tldr": paper.get("summary", "")[:300],
        "key_contributions": [],
        "methods": [],
        "results": [],
        "why_it_matters": "See paper.",
        "citation": f"{first_author} et al., {year}",
    }


def _build_prompt_content(paper: dict) -> str:
    return SUMMARIZER_PROMPT.format(
        title=paper.get("title", ""),
        authors=", ".join(paper.get("authors", [])),
        published=paper.get("published", ""),
        abstract=paper.get("summary", ""),
    )


class SummarizerService:
    """
    Pure Python & Groq SDK summarization service.
    Zero LangChain dependency, high throughput, and memory efficient.
    """

    # ------------------------------------------------------------------
    # Async path — used by ResearchAgent.run_async() & async state graph
    # ------------------------------------------------------------------
    @staticmethod
    async def summarize_async(paper: dict) -> dict:
        """
        Calls Groq asynchronously. Concurrency bounded by caller semaphore.
        """
        client = _get_async_client()
        prompt_content = _build_prompt_content(paper)
        messages = [
            {"role": "user", "content": prompt_content}
        ]
        try:
            response = await client.chat.completions.create(
                model=settings.SUMMARY_MODEL_NAME,
                messages=messages,
                temperature=0.1,
                max_tokens=1400,
            )
            raw = response.choices[0].message.content.strip()
            return extract_json(raw)
        except Exception as e:
            logger.error("Async LLM summary failed for '%s': %s", paper.get("title", "")[:50], e)
            return _fallback_summary(paper)

    # ------------------------------------------------------------------
    # Sync path — kept for synchronous scripts and legacy tests
    # ------------------------------------------------------------------
    @staticmethod
    def summarize(paper: dict) -> dict:
        client = _get_sync_client()
        prompt_content = _build_prompt_content(paper)
        messages = [
            {"role": "user", "content": prompt_content}
        ]
        try:
            response = client.chat.completions.create(
                model=settings.SUMMARY_MODEL_NAME,
                messages=messages,
                temperature=0.1,
                max_tokens=1400,
            )
            raw = response.choices[0].message.content.strip()
            return extract_json(raw)
        except Exception as e:
            logger.error("Sync LLM summary failed: %s", e)
            return _fallback_summary(paper)
