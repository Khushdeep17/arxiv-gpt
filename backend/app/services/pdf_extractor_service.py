"""
Full-Paper PDF Text Extraction Service (Deep Read Mode)
=======================================================
On-demand asynchronous downloader & extractor for arXiv PDFs using httpx + pypdf.
Runs synchronous PDF decoding in a worker thread (`asyncio.to_thread`) and enforces
strict timeout, size, and page/character budgets so latency and RAM stay bounded.
"""

import asyncio
import io
import logging
import re
from typing import Optional
from urllib.parse import urljoin, urlparse

import httpx
from pypdf import PdfReader

logger = logging.getLogger(__name__)

_ALLOWED_ARXIV_HOSTS = {"arxiv.org", "www.arxiv.org", "export.arxiv.org"}
_MAX_REDIRECT_HOPS = 3
_DEFAULT_TIMEOUT_SECONDS = 20.0
_MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MB ceiling per single-paper deep dive
_MAX_EXTRACTED_PAGES = 24
_MAX_EXTRACTED_CHARS = 13500
_MIN_USEFUL_CHARS = 400


def slice_balanced_text(text: str, max_chars: int = _MAX_EXTRACTED_CHARS) -> str:
    """
    Preserves high-signal coverage across Intro, Core Methods, and Experiments/Conclusion
    when extracted full-paper text exceeds the LLM token budget.
    """
    if not text or len(text) <= max_chars:
        return text

    front_len = int(max_chars * 0.30)
    mid_len = int(max_chars * 0.35)
    end_len = max(200, max_chars - front_len - mid_len - 120)

    front = text[:front_len].strip()

    mid_start = max(front_len, int(len(text) * 0.36))
    mid_end = min(len(text) - end_len, mid_start + mid_len)
    if mid_end <= mid_start:
        mid = ""
    else:
        mid = text[mid_start:mid_end].strip()

    end = text[-end_len:].strip()

    parts = [f"[Paper Opening & Introduction]\n{front}"]
    if mid:
        parts.append(f"[Methodology & Core Design]\n{mid}")
    parts.append(f"[Experiments, Results & Conclusion]\n{end}")
    return "\n\n...\n\n".join(parts)[:max_chars]


def _normalize_arxiv_pdf_url(url: str) -> Optional[str]:
    """Validate an arXiv abs/pdf URL against trusted hosts and return a canonical HTTPS PDF URL."""
    if not url or not isinstance(url, str):
        return None
    clean = url.strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https"):
        return None
    if parsed.username or parsed.password:
        return None
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_ARXIV_HOSTS:
        return None

    path = parsed.path or "/"
    if "/abs/" in path:
        path = path.replace("/abs/", "/pdf/", 1)
    netloc = f"{host}:{parsed.port}" if parsed.port else host
    return parsed._replace(scheme="https", netloc=netloc, path=path).geturl()


def _clean_extracted_text(text: str) -> str:
    """Repairs line-wrapped hyphenation and collapses excessive whitespace."""
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text_from_pdf_bytes(
    pdf_bytes: bytes,
    max_pages: int = _MAX_EXTRACTED_PAGES,
    max_chars: int = _MAX_EXTRACTED_CHARS,
) -> Optional[str]:
    """
    Extracts key narrative sections (front pages + experiments/conclusion) from PDF bytes.
    Stops before the References section on trailing pages to preserve token budget.
    """
    if not pdf_bytes or len(pdf_bytes) < 64:
        return None

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    return None
            except Exception:
                return None

        total_pages = len(reader.pages)
        if total_pages == 0:
            return None

        if total_pages <= max_pages:
            selected_indices = list(range(total_pages))
        else:
            # Cover front main body pages (Title through Experiments/Conclusion) + final 2 pages
            front_count = max(1, max_pages - 2)
            front = list(range(front_count))
            tail = list(range(max(front_count, total_pages - 2), total_pages))
            selected_indices = front + tail

        chunks = []
        total_len = 0
        ref_pattern = re.compile(r"(?im)^\s*(?:\d+\s+)?(references|bibliography)\s*$")
        # Read all selected main-body pages (up to 3x max_chars raw) before balanced slicing
        raw_read_cap = max(max_chars * 3, 45000)

        for idx in selected_indices:
            try:
                raw_page = reader.pages[idx].extract_text() or ""
            except Exception:
                continue

            cleaned = _clean_extracted_text(raw_page)
            if not cleaned:
                continue

            # Trim trailing bibliography section once past abstract/intro
            if idx >= 2:
                ref_match = ref_pattern.search(cleaned)
                if ref_match:
                    cleaned = cleaned[: ref_match.start()].strip()
                    if cleaned:
                        chunks.append(f"[Page {idx + 1}]\n{cleaned}")
                    break

            chunks.append(f"[Page {idx + 1}]\n{cleaned}")
            total_len += len(cleaned)
            if total_len >= raw_read_cap:
                break

        combined = "\n\n".join(chunks).strip()
        if len(combined) < _MIN_USEFUL_CHARS:
            return None

        if len(combined) > max_chars:
            return slice_balanced_text(combined, max_chars=max_chars)

        return combined
    except Exception as exc:
        logger.warning("Failed to parse PDF bytes with pypdf: %s", exc)
        return None


async def fetch_and_extract_pdf_text(
    pdf_url: str,
    timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = _MAX_PDF_BYTES,
    max_pages: int = _MAX_EXTRACTED_PAGES,
    max_chars: int = _MAX_EXTRACTED_CHARS,
) -> Optional[str]:
    """
    Asynchronously fetches an arXiv PDF and returns extracted section text,
    falling back gracefully to None on network/timeout/size errors.
    """
    target_url = _normalize_arxiv_pdf_url(pdf_url)
    if not target_url:
        return None

    try:
        pdf_bytes: Optional[bytes] = None
        current_url = target_url
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_seconds),
            follow_redirects=False,
            headers={"User-Agent": "arXiv-GPT/1.0 (Academic Research Assistant)"},
        ) as client:
            for _ in range(_MAX_REDIRECT_HOPS + 1):
                async with client.stream("GET", current_url) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("location")
                        next_url = _normalize_arxiv_pdf_url(urljoin(current_url, location or ""))
                        if not next_url:
                            logger.warning("Blocked unsafe PDF redirect target from %s", current_url)
                            return None
                        current_url = next_url
                        continue

                    if response.status_code != 200:
                        logger.warning("PDF fetch HTTP %s for %s", response.status_code, current_url)
                        return None

                    content_length = response.headers.get("content-length")
                    if content_length and content_length.isdigit() and int(content_length) > max_bytes:
                        logger.warning("PDF exceeds size cap (%s bytes) for %s", content_length, current_url)
                        return None

                    buf = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=65536):
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            logger.warning("PDF stream exceeded %d bytes for %s", max_bytes, current_url)
                            return None
                    pdf_bytes = bytes(buf)
                    break

        if pdf_bytes is None:
            logger.warning("Exceeded max redirect hops fetching %s", target_url)
            return None

        if b"%PDF" not in pdf_bytes[:1024]:
            logger.warning("Non-PDF payload returned from %s", current_url)
            return None

        extracted = await asyncio.to_thread(
            extract_text_from_pdf_bytes, pdf_bytes, max_pages, max_chars
        )
        if extracted:
            logger.info("Extracted %d chars from full PDF: %s", len(extracted), current_url)
        return extracted
    except Exception as exc:
        logger.warning("Full PDF fetch/extract skipped for %s: %s", target_url, exc)
        return None
