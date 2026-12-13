import asyncio
import json
import logging
import re
from typing import Any, Optional

from groq import AsyncGroq, Groq
from app.core.config import settings
from app.services.groq_errors import is_groq_auth_error, log_groq_failure
from app.services.pdf_extractor_service import slice_balanced_text

logger = logging.getLogger(__name__)


def is_valid_structured_summary(summary: Any) -> bool:
    """
    Returns True only when a summary contains real extracted insights rather than
    an empty/degraded fallback stub, preventing corrupted entries from poisoning caches.
    """
    if not isinstance(summary, dict):
        return False
    return bool(
        summary.get("key_contributions")
        or summary.get("methods")
        or summary.get("results")
    )


class UpstreamRateLimitError(RuntimeError):
    """Raised when Groq rejects a request due to TPM/RPM sliding-window limits."""

    def __init__(self, message: str, retry_after: int = 30):
        super().__init__(message)
        self.retry_after = max(5, int(retry_after))

# ---------------------------------------------------------------------------
# Prompt Templates v2 (Abstract Scan & Full-PDF Deep Read)
# ---------------------------------------------------------------------------
_JSON_SCHEMA_SPEC = """{
  "tldr": "1-2 crisp sentences capturing the core problem, approach, and headline takeaway.",
  "key_contributions": [
    "Specific novelty or claim compared to prior work (2-3 concrete bullets)."
  ],
  "methods": [
    "Concrete architecture, algorithm, training objective, or framework details (2-4 bullets)."
  ],
  "results": [
    "Key empirical benchmarks, datasets, baseline comparisons, or quantitative gains verbatim where stated; if quantitative metrics are absent, state the reported qualitative findings cleanly (2-4 bullets)."
  ],
  "why_it_matters": "1-2 sentences explaining scientific/practical significance and any stated scope or limitations.",
  "citation": "FirstAuthorSurname et al., YEAR"
}"""

_DEEP_DIVE_JSON_SCHEMA_SPEC = """{
  "tldr": "3-4 comprehensive sentences: background problem, the paper's exact core innovation, strongest empirical result across benchmarks, and headline conclusion.",
  "key_contributions": [
    "Contribution Label: Detailed technical explanation of the theoretical, algorithmic, or architectural novelty and how it differs from prior work (4-5 thorough bullets)."
  ],
  "methods": [
    "Technical Component / Training Stage: In-depth breakdown of model architecture, mathematical/loss formulation, algorithm steps, hyperparameters, data curation, or inference pipeline extracted from the paper (5-7 thorough bullets)."
  ],
  "results": [
    "Benchmark / Ablation / Comparison: Detailed empirical outcomes naming exact datasets, baselines, model scales, metrics (e.g. percentages, BLEU, F1, latency, FLOPs, speedups), and ablation findings from the experiments section (5-7 thorough bullets)."
  ],
  "why_it_matters": "3-4 rich sentences covering real-world/scientific significance, compute or reproducibility takeaways, AND 'Limitations & Caveats:' stating constraints or failure modes identified by the paper.",
  "citation": "FirstAuthorSurname et al., YEAR"
}"""

ABSTRACT_SYSTEM_PROMPT = f"""You are a senior research scientist producing crisp, accurate, scannable literature notes for researchers and students.

Rules:
- Return ONLY a valid JSON object matching the exact schema below — no markdown fences, no commentary.
- Strict Grounding: Rely ONLY on the provided Title, Metadata, and Abstract. NEVER fabricate datasets, sample sizes, baselines, numbers, or claims not explicitly present.
- Preserve Concrete Technical Signal: Keep named architectures, models, benchmarks, datasets, and exact metrics (e.g., "+4.2%", "85.3 MMLU", "2.1x speedup") intact instead of vague phrasing.
- Separate Insight Clearly:
  * "key_contributions" = what is new / proposed
  * "methods" = how the proposed system or study operates
  * "results" = observed evidence, benchmarks, or theoretical findings
- If single author, format citation as "Surname, YEAR"; if multiple authors, "FirstAuthorSurname et al., YEAR".

Schema:
{_JSON_SCHEMA_SPEC}"""

FULL_PAPER_SYSTEM_PROMPT = f"""You are an expert research scientist writing an exhaustive, publication-grade Deep Dive technical review of a full research paper for PhD scholars and engineers.

Rules:
- Return ONLY a valid JSON object matching the exact schema below — no markdown fences, no commentary.
- Strict Grounding: Rely ONLY on the provided title, abstract, and extracted full-paper PDF text. NEVER invent benchmarks, ablations, or numbers not present in the paper.
- Maximize Technical Depth & Detail (do NOT be overly brief — give a genuinely comprehensive breakdown so a researcher does not miss critical nuances):
  * Prefix every bullet cleanly with a concise plain-text label and colon without Markdown asterisks (e.g. "Sparse Routing Objective: ...", "WMT14 & MMLU Evaluations: ...", "Scaling Ablation: ...") for crisp rendering.
  * "key_contributions": 4-5 detailed bullets explaining each distinct theoretical, algorithmic, systems, or empirical advance over prior work.
  * "methods": 5-7 deeply technical bullets extracting exact model architecture, objective functions, optimization details, hyperparameters, data pipelines, and inference mechanics.
  * "results": 5-7 evidence-packed bullets reporting exact datasets, baselines, numerical scores, relative improvements, compute/latency comparisons, and key ablation studies.
  * "why_it_matters": 3-4 substantive sentences synthesizing broader scientific/practical impact and explicitly noting Limitations & Caveats from the paper.
- If single author, format citation as "Surname, YEAR"; if multiple authors, "FirstAuthorSurname et al., YEAR".

Schema:
{_DEEP_DIVE_JSON_SCHEMA_SPEC}"""

# Legacy alias kept for external reference compatibility
SUMMARIZER_PROMPT = ABSTRACT_SYSTEM_PROMPT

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


def _normalize_bullets(val: Any) -> list[str]:
    if not isinstance(val, list):
        return [str(val).strip()] if isinstance(val, str) and val.strip() else []
    cleaned = []
    seen = set()
    for item in val:
        text = str(item).strip()
        if text and text not in seen:
            cleaned.append(text)
            seen.add(text)
    return cleaned


def extract_json(text: str) -> dict:
    """Parses and normalizes a 6-field summary JSON payload from raw LLM text."""
    clean = re.sub(r"<think>[\s\S]*?</think>", "", str(text or "")).strip()
    clean = re.sub(r"^```(?:json)?\s*|\s*```$", "", clean, flags=re.IGNORECASE).strip()

    match = re.search(r"\{.*\}", clean, re.DOTALL)
    if not match:
        raise ValueError("No JSON found in LLM response")

    raw_data = json.loads(match.group())
    return {
        "tldr": str(raw_data.get("tldr", "")).strip(),
        "key_contributions": _normalize_bullets(raw_data.get("key_contributions")),
        "methods": _normalize_bullets(raw_data.get("methods")),
        "results": _normalize_bullets(raw_data.get("results")),
        "why_it_matters": str(raw_data.get("why_it_matters", "")).strip(),
        "citation": str(raw_data.get("citation", "")).strip(),
    }


def _fallback_summary(paper: dict) -> dict:
    """Sentence-aware safe fallback when the LLM call fails."""
    authors = paper.get("authors") or []
    first_author = authors[0].split()[-1] if authors and str(authors[0]).strip() else "Unknown"
    year = str(paper.get("published", "????"))[:4]
    raw_abs = " ".join(str(paper.get("summary", "")).split())
    sentences = re.split(r"(?<=[.!?])\s+", raw_abs)
    concise_tldr = " ".join(sentences[:2])[:340].strip() if raw_abs else "Summary unavailable."

    return {
        "tldr": concise_tldr,
        "key_contributions": [],
        "methods": [],
        "results": [],
        "why_it_matters": "Review the linked arXiv paper for complete methodology and experimental results.",
        "citation": f"{first_author} et al., {year}" if len(authors) > 1 else f"{first_author}, {year}",
    }


def _build_messages(paper: dict, max_full_text_chars: int = 13500) -> list[dict]:
    authors = paper.get("authors", [])
    authors_str = ", ".join(authors) if isinstance(authors, list) else str(authors)
    full_text = str(paper.get("full_text") or "").strip()

    if full_text:
        bounded_text = slice_balanced_text(full_text, max_chars=max_full_text_chars)
        bounded_abs = str(paper.get("summary", ""))[:1200]
        system_prompt = FULL_PAPER_SYSTEM_PROMPT
        user_content = (
            f"Title: {paper.get('title', '')}\n"
            f"Authors: {authors_str}\n"
            f"Published: {paper.get('published', '')}\n\n"
            f"Abstract:\n{bounded_abs}\n\n"
            f"Extracted Full-Paper Text:\n{bounded_text}"
        )
    else:
        system_prompt = ABSTRACT_SYSTEM_PROMPT
        user_content = (
            f"Title: {paper.get('title', '')}\n"
            f"Authors: {authors_str}\n"
            f"Published: {paper.get('published', '')}\n\n"
            f"Abstract:\n{paper.get('summary', '')}"
        )

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]


def _extract_retry_after_seconds(exc: Exception, default: int = 25) -> int:
    resp = getattr(exc, "response", None)
    if resp is not None and getattr(resp, "headers", None):
        hdr = resp.headers.get("retry-after")
        if hdr:
            try:
                return max(5, int(float(hdr)))
            except ValueError:
                pass
    match = re.search(r"try again in\s+(\d+(?:\.\d+)?)s", str(exc), re.IGNORECASE)
    if match:
        return max(5, int(float(match.group(1)) + 1))
    return default


def _is_payload_too_large_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    msg = str(exc).lower()
    return status_code == 413 or "413" in msg or "request too large" in msg or "reduce your message size" in msg


def _is_rate_limit_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    msg = str(exc).lower()
    return status_code == 429 or "429" in msg or ("rate_limit_exceeded" in msg and not _is_payload_too_large_error(exc))


def _build_prompt_content(paper: dict) -> str:
    """Kept for backward-compatible inspection/unit tests."""
    return "\n\n".join(m["content"] for m in _build_messages(paper))


def _build_completion_kwargs(
    messages: list[dict],
    max_tokens: int,
    reasoning_effort: str = "low",
) -> dict[str, Any]:
    """Build Groq completion kwargs with task-appropriate reasoning effort for gpt-oss models."""
    kwargs: dict[str, Any] = {
        "model": settings.SUMMARY_MODEL_NAME,
        "messages": messages,
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    if reasoning_effort and "gpt-oss" in settings.SUMMARY_MODEL_NAME.lower():
        kwargs["reasoning_effort"] = reasoning_effort
    return kwargs


def _strip_unsupported_kwargs(kwargs: dict[str, Any], exc: Exception) -> bool:
    """Remove unsupported optional parameters on fallback retry; returns True if kwargs changed."""
    err_msg = str(exc).lower()
    changed = False
    for opt in ("response_format", "reasoning_effort"):
        if opt in err_msg and opt in kwargs:
            kwargs.pop(opt, None)
            changed = True
    return changed


class SummarizerService:
    """
    Pure Python & Groq SDK summarization service.
    Supports both fast Abstract Scan and deep Full-Paper PDF extraction.
    """

    @staticmethod
    async def _create_completion_async(
        client: AsyncGroq,
        messages: list[dict],
        max_tokens: int,
        reasoning_effort: str = "low",
    ):
        kwargs = _build_completion_kwargs(messages, max_tokens, reasoning_effort=reasoning_effort)
        try:
            return await client.chat.completions.create(**kwargs)
        except Exception as exc:
            if _strip_unsupported_kwargs(kwargs, exc):
                return await client.chat.completions.create(**kwargs)
            raise

    @staticmethod
    async def _summarize_core_async(paper: dict, raise_on_rate_limit: bool = False) -> dict:
        has_full_text = bool(str(paper.get("full_text") or "").strip())
        # Abstract scan uses low reasoning (fast structured extraction); full-PDF uses medium reasoning for deeper synthesis
        reasoning_effort = "medium" if has_full_text else "low"
        token_budget = 2600 if has_full_text else 1200
        messages = _build_messages(paper, max_full_text_chars=13500)
        max_attempts = 1 if raise_on_rate_limit else 2
        op_name = "SummarizerService.summarize_deep_dive_async" if raise_on_rate_limit else "SummarizerService.summarize_async"
        paper_label = paper.get("title", "")[:50]

        for attempt in range(max_attempts):
            try:
                client = _get_async_client()
                try:
                    response = await SummarizerService._create_completion_async(
                        client, messages, token_budget, reasoning_effort=reasoning_effort
                    )
                except Exception as exc:
                    if has_full_text and _is_payload_too_large_error(exc):
                        logger.warning("Deep-dive payload exceeded model TPM window; retrying with compact 7.5k char slice.")
                        compact_messages = _build_messages(paper, max_full_text_chars=7500)
                        response = await SummarizerService._create_completion_async(
                            client, compact_messages, 2000, reasoning_effort="low"
                        )
                    else:
                        raise

                raw = (response.choices[0].message.content or "").strip()
                parsed = extract_json(raw)
                if not parsed["tldr"]:
                    parsed["tldr"] = _fallback_summary(paper)["tldr"]
                if not is_valid_structured_summary(parsed):
                    raise ValueError("LLM returned empty contribution/method/result sections")
                return parsed
            except Exception as e:
                if is_groq_auth_error(e):
                    log_groq_failure(
                        logger,
                        op_name,
                        e,
                        f"Returning fallback summary for '{paper_label}' without retrying.",
                        final=True,
                    )
                    return _fallback_summary(paper)

                if raise_on_rate_limit and (_is_rate_limit_error(e) or _is_payload_too_large_error(e)):
                    retry_secs = _extract_retry_after_seconds(e, default=25)
                    raise UpstreamRateLimitError(
                        f"AI token rate limit reached. Please wait ~{retry_secs}s and try Deep Dive again.",
                        retry_after=retry_secs,
                    ) from e

                is_last_attempt = attempt >= max_attempts - 1
                if not is_last_attempt:
                    if _is_rate_limit_error(e) or _is_payload_too_large_error(e):
                        wait_secs = min(_extract_retry_after_seconds(e, default=4), 15)
                        logger.warning(
                            "Groq TPM/rate limit during batch summarize for '%s'; retrying after %.1fs.",
                            paper.get("title", "")[:40],
                            wait_secs,
                        )
                        await asyncio.sleep(wait_secs)
                        continue
                    log_groq_failure(
                        logger,
                        op_name,
                        e,
                        f"Retrying once for '{paper.get('title', '')[:40]}'.",
                        final=False,
                    )
                    await asyncio.sleep(0.5)
                    continue

                log_groq_failure(
                    logger,
                    op_name,
                    e,
                    f"Returning fallback summary for '{paper_label}'.",
                    final=True,
                )
                return _fallback_summary(paper)

    @staticmethod
    async def summarize_async(paper: dict) -> dict:
        """Calls Groq asynchronously with silent safe fallback for batch pipelines."""
        return await SummarizerService._summarize_core_async(paper, raise_on_rate_limit=False)

    @staticmethod
    async def summarize_deep_dive_async(paper: dict) -> dict:
        """Single-paper Deep Dive path: auto-shrinks on 413 and surfaces 429 cooldowns clearly."""
        return await SummarizerService._summarize_core_async(paper, raise_on_rate_limit=True)

    @staticmethod
    def summarize(paper: dict) -> dict:
        has_full_text = bool(str(paper.get("full_text") or "").strip())
        reasoning_effort = "medium" if has_full_text else "low"
        token_budget = 2600 if has_full_text else 1500
        messages = _build_messages(paper, max_full_text_chars=13500)
        kwargs = _build_completion_kwargs(messages, token_budget, reasoning_effort=reasoning_effort)
        try:
            client = _get_sync_client()
            try:
                response = client.chat.completions.create(**kwargs)
            except Exception as exc:
                if _strip_unsupported_kwargs(kwargs, exc):
                    response = client.chat.completions.create(**kwargs)
                else:
                    raise

            raw = (response.choices[0].message.content or "").strip()
            parsed = extract_json(raw)
            if not parsed["tldr"]:
                parsed["tldr"] = _fallback_summary(paper)["tldr"]
            return parsed
        except Exception as e:
            log_groq_failure(
                logger,
                "SummarizerService.summarize",
                e,
                f"Returning fallback summary for '{paper.get('title', '')[:50]}'.",
                final=True,
            )
            return _fallback_summary(paper)
