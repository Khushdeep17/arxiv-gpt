import asyncio
import json
import re
import logging
from groq import AsyncGroq
from langchain_groq import ChatGroq
from langchain.prompts import ChatPromptTemplate
from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Shared prompt template (used by both sync and async paths)
# ---------------------------------------------------------------------------
PROMPT = ChatPromptTemplate.from_template("""
You summarize research papers for a dashboard that users scan in under 30 seconds.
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
""")

# ---------------------------------------------------------------------------
# Sync LLM client — kept for backward-compatibility (cached summaries path)
# ---------------------------------------------------------------------------
llm = ChatGroq(
    model="openai/gpt-oss-120b",
    groq_api_key=settings.GROQ_API_KEY,
    temperature=0.1,
    max_tokens=1400,
)

# ---------------------------------------------------------------------------
# Async Groq client — created ONCE per process (connection pool is reused)
# ---------------------------------------------------------------------------
_async_groq_client: AsyncGroq | None = None


def _get_async_client() -> AsyncGroq:
    """Lazily initialise the shared AsyncGroq client (thread-safe singleton)."""
    global _async_groq_client
    if _async_groq_client is None:
        _async_groq_client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _async_groq_client


def extract_json(text: str) -> dict:
    match = re.search(r'\{.*\}', text, re.DOTALL)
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


class SummarizerService:
    """
    Provides both a synchronous `summarize` method (backward-compatible) and
    an asynchronous `summarize_async` method used by the parallel agent path.
    """

    # ------------------------------------------------------------------
    # Async path  ← Phase 1: used by ResearchAgent.run_async()
    # ------------------------------------------------------------------
    @staticmethod
    async def summarize_async(paper: dict) -> dict:
        """
        Calls Groq asynchronously.  Designed to be gathered in parallel via
        asyncio.gather so N papers are summarised concurrently.
        """
        client = _get_async_client()
        messages = PROMPT.format_messages(
            title=paper["title"],
            authors=", ".join(paper.get("authors", [])),
            published=paper.get("published", ""),
            abstract=paper.get("summary", ""),
        )
        # Convert LangChain message objects → plain dicts for the raw Groq client
        groq_messages = [
            {"role": m.type if m.type != "human" else "user", "content": m.content}
            for m in messages
        ]
        try:
            response = await client.chat.completions.create(
                model="openai/gpt-oss-120b",
                messages=groq_messages,
                temperature=0.1,
                max_tokens=1400,
            )
            raw = response.choices[0].message.content.strip()
            return extract_json(raw)
        except Exception as e:
            logger.error(f"Async LLM summary failed for '{paper.get('title', '')[:50]}': {e}")
            return _fallback_summary(paper)

    # ------------------------------------------------------------------
    # Sync path  ← kept for backward-compat / tests that mock this method
    # ------------------------------------------------------------------
    @staticmethod
    def summarize(paper: dict) -> dict:
        try:
            response = llm.invoke(
                PROMPT.format_messages(
                    title=paper["title"],
                    authors=", ".join(paper.get("authors", [])),
                    published=paper.get("published", ""),
                    abstract=paper.get("summary", ""),
                )
            ).content.strip()
            return extract_json(response)
        except Exception as e:
            logger.error(f"LLM summary failed: {e}")
            return _fallback_summary(paper)