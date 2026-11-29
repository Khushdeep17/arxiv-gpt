"""
Shared validation, grounding, compression, and retrieval scoring utilities
for arXiv-GPT evaluation_v2.

Reuses the production Pydantic V2 contracts and fallback detectors directly
from backend/app/ so evaluation metrics accurately reflect runtime guarantees.
"""

import re
from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.models.schemas import Summary, Synthesis
from app.services.persistence_service import _is_fallback_summary
from app.services.summarizer_service import is_valid_structured_summary

SUMMARY_FIELDS = (
    "tldr",
    "key_contributions",
    "methods",
    "results",
    "why_it_matters",
    "citation",
)

SYNTHESIS_FIELDS = (
    "executive_summary",
    "consensus",
    "contrasts",
    "open_gaps",
)

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "by", "for", "from", "in", "into",
    "is", "of", "on", "or", "the", "to", "via", "with", "using", "based",
}

# Match quantitative metrics: percentages, multipliers (3x / 10x), decimals, integers >= 2 digits
_NUMERIC_TOKEN_RE = re.compile(r"\b\d+(?:[.,]\d+)?(?:\s?%|x|X|ms|s|fps|B|M|K|GB|MB)?\b")
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")


def count_summary_words(summary: dict[str, Any]) -> int:
    """Count total rendered words across all 6 structured Summary fields."""
    if not isinstance(summary, dict):
        return 0
    total = 0
    for field in SUMMARY_FIELDS:
        val = summary.get(field)
        if isinstance(val, list):
            total += sum(len(str(item).split()) for item in val)
        elif val is not None:
            total += len(str(val).split())
    return total


def count_field_words(summary: dict[str, Any], field: str) -> int:
    """Count words in a single Summary field (string or list of strings)."""
    val = summary.get(field)
    if isinstance(val, list):
        return sum(len(str(item).split()) for item in val)
    if val is not None:
        return len(str(val).split())
    return 0


def validate_summary_record(summary: Any) -> dict[str, Any]:
    """
    Validate a single paper summary against:
      1. Strict 6-field Pydantic V2 Summary contract
      2. Non-fallback check (real LLM output, not _fallback_summary stub)
      3. Field-level completeness across all 6 fields
    """
    if not isinstance(summary, dict):
        return {
            "pydantic_valid": False,
            "non_fallback": False,
            "completeness": 0.0,
            "filled_fields": 0,
            "total_words": 0,
        }

    pydantic_valid = False
    try:
        Summary(**summary)
        pydantic_valid = True
    except Exception:
        pydantic_valid = False

    non_fallback = bool(
        is_valid_structured_summary(summary) and not _is_fallback_summary(summary)
    )

    filled = 0
    for field in SUMMARY_FIELDS:
        val = summary.get(field)
        if field in ("key_contributions", "methods", "results"):
            if isinstance(val, list) and any(len(str(x).strip()) > 8 for x in val):
                filled += 1
        elif field == "citation":
            if isinstance(val, str) and len(val.strip()) >= 6:
                filled += 1
        else:
            if isinstance(val, str) and len(val.strip()) > 15:
                filled += 1

    return {
        "pydantic_valid": pydantic_valid,
        "non_fallback": non_fallback,
        "completeness": filled / len(SUMMARY_FIELDS),
        "filled_fields": filled,
        "total_words": count_summary_words(summary),
    }


def validate_synthesis_record(synthesis: Any) -> dict[str, Any]:
    """Validate 4-field cross-paper Synthesis against Pydantic V2 + fallback markers."""
    if not isinstance(synthesis, dict):
        return {"pydantic_valid": False, "non_fallback": False}

    pydantic_valid = False
    try:
        Synthesis(**synthesis)
        pydantic_valid = True
    except Exception:
        pydantic_valid = False

    exec_sum = str(synthesis.get("executive_summary", ""))
    open_gaps = synthesis.get("open_gaps") or []
    is_fallback = (
        exec_sum.startswith("Cross-paper analysis for '")
        and any(
            "Further empirical evaluation on out-of-domain benchmarks" in str(g)
            for g in open_gaps
        )
    )

    non_fallback = bool(
        pydantic_valid
        and not is_fallback
        and len(exec_sum.strip()) > 20
        and all(bool(synthesis.get(k)) for k in ("consensus", "contrasts", "open_gaps"))
    )
    return {
        "pydantic_valid": pydantic_valid,
        "non_fallback": non_fallback,
    }


def compute_compression_metrics(source_text: str, summary: dict[str, Any]) -> dict[str, Any]:
    """Compute matched source-to-summary word & character compression ratios."""
    src_words = len(str(source_text or "").split())
    sum_words = count_summary_words(summary)
    ratio = (src_words / sum_words) if (src_words > 0 and sum_words > 0) else None
    return {
        "source_words": src_words,
        "summary_words": sum_words,
        "compression_ratio": round(ratio, 3) if ratio is not None else None,
    }


def _normalize_numeric_corpus(text: str) -> str:
    """Normalize commas and spaces before units for numeric matching."""
    cleaned = str(text or "").replace(",", "")
    return cleaned.lower()


def _extract_core_number(token: str) -> str:
    """Extract leading numeric core (e.g., '28.4%' -> '28.4', '10,000' -> '10000')."""
    stripped = token.strip().replace(",", "")
    m = re.match(r"^\d+(?:\.\d+)?", stripped)
    return m.group(0) if m else stripped


def compute_numeric_grounding(source_text: str, summary: dict[str, Any]) -> dict[str, Any]:
    """
    Verify quantitative claims in generated `methods` and `results` against `source_text`.

    Ignores trivial single-digit enumerators (1-9 without units) and 4-digit years,
    checking whether every specific benchmark number, percentage, scale, or multiplier
    appears in the source abstract or full-PDF text.
    """
    if not isinstance(summary, dict) or not source_text:
        return {"checked_numbers": 0, "grounded_numbers": 0, "grounding_rate": None}

    norm_source = _normalize_numeric_corpus(source_text)
    target_segments = []
    for key in ("methods", "results"):
        val = summary.get(key)
        if isinstance(val, list):
            target_segments.extend(str(x) for x in val)
        elif val:
            target_segments.append(str(val))
    target_text = " ".join(target_segments).replace(",", "")

    candidates: list[str] = []
    for raw_tok in _NUMERIC_TOKEN_RE.findall(target_text):
        tok = raw_tok.strip()
        core = _extract_core_number(tok)
        if not core or _YEAR_RE.match(core):
            continue
        # Skip bare single-digit integers (e.g., "3 layers", "2 tasks") unless accompanied by unit/decimal
        if tok.isdigit() and len(tok) == 1:
            continue
        candidates.append(core)

    if not candidates:
        return {"checked_numbers": 0, "grounded_numbers": 0, "grounding_rate": None}

    grounded = 0
    ungrounded: list[str] = []
    for core in candidates:
        # Match numeric core as standalone token prefix/boundary or decimal equivalence (e.g. 28.0 vs 28)
        pattern = rf"(?<!\d){re.escape(core)}(?!\d)"
        alt_core = core.rstrip("0").rstrip(".") if "." in core else core
        alt_pattern = rf"(?<!\d){re.escape(alt_core)}(?!\d)"
        if re.search(pattern, norm_source) or (alt_core and re.search(alt_pattern, norm_source)):
            grounded += 1
        else:
            ungrounded.append(core)

    return {
        "checked_numbers": len(candidates),
        "grounded_numbers": grounded,
        "grounding_rate": grounded / len(candidates),
        "ungrounded_samples": ungrounded[:5],
    }


def compute_retrieval_relevance(
    raw_query: str,
    query_plan: dict[str, Any] | None,
    papers: list[dict[str, Any]],
) -> dict[str, Any]:
    """
    Automated retrieval relevance metric combining:
      1. Meaningful query + planner keyword match rate across retrieved papers
      2. TF-IDF cosine similarity between query (+ planned terms) and retrieved paper texts
    """
    if not papers:
        return {
            "term_hit_rate": 0.0,
            "top1_term_match": False,
            "tfidf_cosine_mean": 0.0,
            "tfidf_cosine_max": 0.0,
        }

    query_tokens = [
        t for t in re.findall(r"[a-z0-9]+", raw_query.lower())
        if len(t) >= 2 and t not in _STOPWORDS
    ]
    planned_terms = []
    if isinstance(query_plan, dict):
        for phrase in query_plan.get("search_terms", []):
            planned_terms.extend(
                t for t in re.findall(r"[a-z0-9]+", str(phrase).lower())
                if len(t) >= 2 and t not in _STOPWORDS
            )
    all_terms = list(dict.fromkeys(query_tokens + planned_terms))

    paper_texts = [
        f"{p.get('title', '')} {p.get('abstract') or p.get('summary') or ''}".strip()
        for p in papers
    ]

    hit_scores = []
    for text in paper_texts:
        lower = text.lower()
        if query_tokens:
            matched = sum(1 for t in query_tokens if t in lower)
            hit_scores.append(matched / len(query_tokens))
        else:
            hit_scores.append(1.0)

    top1_match = hit_scores[0] > 0.0 if hit_scores else False

    expanded_query = f"{raw_query} {' '.join(planned_terms)}".strip()
    try:
        vec = TfidfVectorizer(stop_words="english")
        matrix = vec.fit_transform([expanded_query] + paper_texts)
        sims = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
        cos_mean = float(sims.mean()) if len(sims) else 0.0
        cos_max = float(sims.max()) if len(sims) else 0.0
    except ValueError:
        cos_mean = 0.0
        cos_max = 0.0

    return {
        "term_hit_rate": round(sum(1 for s in hit_scores if s > 0) / len(hit_scores), 3),
        "top1_term_match": top1_match,
        "tfidf_cosine_mean": round(cos_mean, 4),
        "tfidf_cosine_max": round(cos_max, 4),
    }
