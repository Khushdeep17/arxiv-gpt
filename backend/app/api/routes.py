import asyncio
import hashlib
import logging
import os
import re
import uuid
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, Depends, status
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.models.schemas import (
    SearchRequest,
    SearchResponse,
    SynthesizeRequest,
    SynthesizeResponse,
    GeneratePdfRequest,
    GeneratePdfResponse,
    DeepDiveRequest,
    DeepDiveResponse,
    ResearchJobSubmitResponse,
    ResearchJobStatusResponse,
    HistoryItemUpdate,
    SavedPaperToggleRequest,
)
from app.models.db_models import User
from app.agent.research_agent import ResearchAgent
from app.core.config import settings
from app.core.redis import cache_delete, cache_get, cache_set
from app.db.session import get_db
from app.services.persistence_service import PersistenceService
from app.services.job_service import JobService
from app.services.pdf_extractor_service import fetch_and_extract_pdf_text
from app.services.summarizer_service import (
    SummarizerService,
    UpstreamRateLimitError,
    is_valid_structured_summary,
)
from app.services.synthesis_service import SynthesisService
from app.services.pdf_service import PDFService
from app.services import storage_service
from app.api.deps import get_current_user, get_optional_current_user
from app.core.rate_limit import rate_limit

logger = logging.getLogger(__name__)
router = APIRouter()


def _effective_max_results(request: SearchRequest, current_user: Optional[User]) -> int:
    """Clamps unauthenticated guest searches to 10 papers across sync and async routes."""
    return request.max_results if current_user is not None else min(request.max_results, 10)


def _authorize_job_access(job: Optional[dict], current_user: Optional[User]) -> None:
    """Enforce owner-only access when job['user_id'] is set, while preserving guest jobs."""
    if not job or job.get("user_id") is None:
        return
    if current_user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required to access this research job",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not JobService.can_access_job(job, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this research job",
        )


# ---------------------------------------------------------------------------
# SDE Milestone 2: Asynchronous Job Decoupling & Server-Sent Events (SSE)
# ---------------------------------------------------------------------------

@router.post(
    "/api/v1/research/jobs",
    response_model=ResearchJobSubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit(guest_limit=3, user_limit=8, window_seconds=60))],
)
async def submit_research_job(
    request: SearchRequest,
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """
    Submits a research job and returns a ticket in < 50ms.
    Decouples long-running multi-step research execution from the HTTP request-response cycle.
    """
    if len(request.query.strip()) < 3:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Query too short (minimum 3 characters)")

    user_id = current_user.id if current_user else None
    effective_max_results = _effective_max_results(request, current_user)

    job = JobService.submit_job(
        query=request.query,
        max_results=effective_max_results,
        generate_pdf=request.generate_pdf,
        generate_synthesis=request.generate_synthesis,
        sort_by=request.sort_by,
        date_range=request.date_range,
        analysis_mode="abstract",
        user_id=user_id,
    )
    return job


@router.get("/api/v1/research/jobs/{job_id}/stream")
async def stream_job_events(
    job_id: str,
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """
    Server-Sent Events (SSE) endpoint providing real-time stage progression updates:
    PLANNING -> FETCHING -> EVALUATING -> SUMMARIZING -> SYNTHESIZING -> COMPLETE.
    """
    job = await JobService.get_job(job_id)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Research job not found")
    _authorize_job_access(job, current_user)

    return StreamingResponse(
        JobService.stream_job_events(job_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/api/v1/research/jobs/{job_id}",
    response_model=ResearchJobStatusResponse,
)
async def get_job_status(
    job_id: str,
    current_user: Optional[User] = Depends(get_optional_current_user),
):
    """
    Retrieves the current state and results for an asynchronous research job.
    """
    job = await JobService.get_job(job_id)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Research job not found")
    _authorize_job_access(job, current_user)
    return job


# ---------------------------------------------------------------------------
# Synchronous / Direct Search Endpoint (Backward-compatible)
# ---------------------------------------------------------------------------

@router.post(
    "/search",
    response_model=SearchResponse,
    dependencies=[Depends(rate_limit(guest_limit=3, user_limit=8, window_seconds=60))],
)
async def search(
    request: SearchRequest,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if len(request.query.strip()) < 3:
        raise HTTPException(400, "Query too short")

    user_id = current_user.id if current_user else None
    effective_max_results = _effective_max_results(request, current_user)

    # Fully async state graph execution
    payload, pdf = await ResearchAgent.run_async(
        request.query,
        effective_max_results,
        request.generate_pdf,
        generate_synthesis=request.generate_synthesis,
        db=db,
        user_id=user_id,
        sort_by=request.sort_by,
        date_range=request.date_range,
        analysis_mode="abstract",
    )

    return {
        **payload,
        "pdf_filename": pdf,
    }


@router.post(
    "/api/v1/research/synthesize",
    response_model=SynthesizeResponse,
    dependencies=[Depends(rate_limit(guest_limit=3, user_limit=8, window_seconds=60))],
)
async def synthesize_papers(
    request: SynthesizeRequest,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    """
    On-demand Cross-Document Comparative Synthesis across currently loaded papers.
    Enables user to generate meta-review insights after initial search completion.
    """
    if not request.papers:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No papers provided for synthesis.")

    synthesis = await SynthesisService.synthesize_async(request.papers, request.query)
    if not synthesis:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Failed to generate synthesis.")

    pdf_filename = None
    if request.generate_pdf:
        try:
            pdf_filename = await asyncio.to_thread(
                PDFService.generate,
                query=request.query,
                papers=request.papers,
                synthesis=synthesis,
            )
            # Upload to S3 for persistent storage on ephemeral hosts
            if pdf_filename:
                try:
                    await asyncio.to_thread(
                        storage_service.upload_and_get_presigned_url,
                        os.path.join("data", pdf_filename),
                    )
                except Exception as exc:
                    logger.warning("S3 upload skipped (non-fatal) in synthesize: %s", exc)
        except Exception as exc:
            logger.warning("PDF compilation failed during synthesis (non-fatal): %s", exc)

    if request.search_id and current_user is not None:
        PersistenceService.update_search_synthesis(
            db=db,
            search_id=request.search_id,
            synthesis=synthesis,
            pdf_filename=pdf_filename,
            user_id=current_user.id,
        )

    return {
        "synthesis": synthesis,
        "pdf_filename": pdf_filename,
    }


@router.post(
    "/api/v1/research/pdf",
    response_model=GeneratePdfResponse,
    dependencies=[Depends(rate_limit(guest_limit=5, user_limit=15, window_seconds=60))],
)
def generate_pdf_report(
    request: GeneratePdfRequest,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    """
    On-demand PDF compilation for loaded research papers and optional synthesis.
    """
    if not request.papers:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No papers provided for PDF generation.")

    pdf_filename = PDFService.generate(
        query=request.query,
        papers=request.papers,
        synthesis=request.synthesis,
    )
    if not pdf_filename:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Failed to compile PDF report.")

    # Upload to S3 for persistent storage on ephemeral hosts
    try:
        storage_service.upload_and_get_presigned_url(
            os.path.join("data", pdf_filename)
        )
    except Exception as exc:
        logger.warning("S3 upload skipped (non-fatal) in generate_pdf: %s", exc)

    if request.search_id and current_user is not None:
        PersistenceService.update_search_pdf(
            db=db,
            search_id=request.search_id,
            pdf_filename=pdf_filename,
            user_id=current_user.id,
        )

    return {"pdf_filename": pdf_filename}


@router.post(
    "/api/v1/research/deep-dive",
    response_model=DeepDiveResponse,
    dependencies=[Depends(rate_limit(guest_limit=6, user_limit=15, window_seconds=60))],
)
async def deep_dive_paper(
    request: DeepDiveRequest,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    """
    Performs an in-depth full-PDF analysis for a single selected paper on demand.
    Caches the comprehensive summary in existing Summary.prompt_version (`v2.0-full`)
    without requiring any PostgreSQL schema changes.
    """
    full_prompt_version = f"{settings.SUMMARY_PROMPT_VERSION}-full"
    redis_key = PersistenceService.build_deep_dive_cache_key(request.url)

    # 1. Check PostgreSQL Summary cache first
    try:
        existing_paper = PersistenceService.find_paper(db, url=request.url)
        if existing_paper is not None:
            cached_row = PersistenceService.get_cached_summary(
                db=db,
                paper_id=existing_paper.id,
                model_name=settings.SUMMARY_MODEL_NAME,
                prompt_version=full_prompt_version,
            )
            if cached_row is not None and (
                cached_row.key_contributions or cached_row.methods or cached_row.results
            ):
                return {
                    "summary": {
                        "tldr": cached_row.tldr,
                        "key_contributions": cached_row.key_contributions,
                        "methods": cached_row.methods,
                        "results": cached_row.results,
                        "why_it_matters": cached_row.why_it_matters,
                        "citation": cached_row.citation,
                    },
                    "analysis_source": "full_pdf",
                    "cached": True,
                }
    except Exception as exc:
        logger.warning("Deep dive DB cache lookup failed (non-fatal): %s", exc)

    # 2. Check Redis cache (only accept complete structured summaries)
    cached_summary = await cache_get(redis_key)
    if is_valid_structured_summary(cached_summary) and cached_summary.get("tldr"):
        return {
            "summary": cached_summary,
            "analysis_source": "full_pdf",
            "cached": True,
        }

    # 3. Fetch & extract balanced full arXiv PDF text sized for Groq 8K TPM ceiling
    extracted_text = await fetch_and_extract_pdf_text(
        request.url,
        timeout_seconds=30.0,
        max_bytes=20 * 1024 * 1024,
        max_pages=24,
        max_chars=13500,
    )
    if not extracted_text:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not download or extract text from this arXiv PDF right now. Open the arXiv PDF directly to read it.",
        )

    # 4. Run high-depth LLM analysis on the extracted full paper (with 413 retry + 429 surface)
    paper_payload = {
        "title": request.title,
        "authors": request.authors,
        "published": request.published or "",
        "category": request.category or "",
        "url": request.url,
        "summary": request.abstract or "",
        "full_text": extracted_text,
    }
    try:
        summary_data = await SummarizerService.summarize_deep_dive_async(paper_payload)
    except UpstreamRateLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
            headers={"Retry-After": str(exc.retry_after)},
        )

    has_structured_sections = bool(
        summary_data.get("key_contributions")
        or summary_data.get("methods")
        or summary_data.get("results")
    )
    if not has_structured_sections:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Deep-dive analysis returned an incomplete response. Please try again in a moment.",
        )

    # 5. Persist in Postgres Summary table (`v2.0-full`) + Redis (24h TTL)
    try:
        paper_row = PersistenceService.get_or_create_paper(
            db,
            {
                "title": request.title,
                "url": request.url,
                "authors": request.authors,
                "published": request.published,
                "category": request.category,
                "abstract": request.abstract,
            },
        )
        PersistenceService.save_summary(
            db=db,
            paper_id=paper_row.id,
            summary_data=summary_data,
            model_name=settings.SUMMARY_MODEL_NAME,
            prompt_version=full_prompt_version,
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("Failed to persist deep-dive summary to Postgres (non-fatal): %s", exc)

    await cache_set(redis_key, summary_data, ttl_seconds=86400)

    return {
        "summary": summary_data,
        "analysis_source": "full_pdf",
        "cached": False,
    }


@router.get("/download_pdf")
@router.get("/api/v1/download_pdf")
def download_pdf(filename: str = Query(...), resolve: bool = Query(default=False)):
    raw = filename.strip()
    if (
        not raw
        or raw in (".", "..")
        or "/" in raw
        or "\\" in raw
        or ".." in raw
        or any(ch in raw for ch in ("\x00", "\r", "\n", '"', "'", ";"))
        or not raw.lower().endswith(".pdf")
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid PDF filename")
    safe = raw
    header_safe = re.sub(r"[^a-zA-Z0-9._ -]", "_", safe) or "report.pdf"

    # --- S3 path: resolve URL or redirect to temporary presigned URL ---
    if storage_service.is_s3_configured():
        s3_key = f"pdfs/{safe}"
        presigned = storage_service.get_presigned_url(s3_key)
        if presigned:
            if resolve:
                return JSONResponse(
                    content={"storage": "s3", "download_url": presigned, "filename": safe},
                    headers={"Cache-Control": "no-store"},
                )
            return RedirectResponse(
                url=presigned,
                status_code=status.HTTP_307_TEMPORARY_REDIRECT,
                headers={
                    "Content-Disposition": f'attachment; filename="{header_safe}"',
                    "Cache-Control": "no-store",
                },
            )

    # --- Local-disk fallback ---
    path = storage_service.find_local_pdf_path(safe)

    if not path:
        raise HTTPException(404, "PDF not found")

    if resolve:
        return {"storage": "local", "download_url": None, "filename": safe}

    return FileResponse(
        path,
        media_type="application/pdf",
        filename=header_safe,
        headers={
            "Content-Disposition": f'attachment; filename="{header_safe}"',
            "Content-Type": "application/pdf",
        },
    )


@router.get("/history")
def get_history(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Returns recent searches scoped to the authenticated user.
    Client-supplied user_id is removed to eliminate IDOR vulnerabilities.
    """
    return PersistenceService.get_recent_searches(db, user_id=current_user.id, limit=limit)


@router.patch("/history/{search_id}")
def update_history_item(
    search_id: uuid.UUID,
    payload: HistoryItemUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Updates history item metadata (renaming custom title or toggling pinned status).
    Guarded by authenticated user ownership.
    """
    updated = PersistenceService.update_search(
        db=db,
        search_id=search_id,
        user_id=current_user.id,
        title=payload.title,
        is_pinned=payload.is_pinned,
    )
    if not updated:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Search history item not found")
    return updated


async def purge_deleted_search_artifacts(
    deleted_papers: list,
    orphaned_pdfs: list[str],
) -> None:
    """Remove unreferenced local/S3 PDFs and Redis deep-dive caches after DB cascade."""
    for pdf_name in orphaned_pdfs:
        if not pdf_name:
            continue
        safe = os.path.basename(pdf_name.replace("\\", "/")).strip()
        if safe and safe not in (".", ".."):
            await asyncio.to_thread(storage_service.delete_local_pdf, safe)
            await asyncio.to_thread(storage_service.delete_pdf, f"pdfs/{safe}")

    cache_keys = set()
    for meta in deleted_papers:
        if meta.get("url"):
            cache_keys.add(PersistenceService.build_deep_dive_cache_key(meta["url"]))
        if meta.get("arxiv_id"):
            cache_keys.add(PersistenceService.build_deep_dive_cache_key(meta["arxiv_id"]))
    for key in cache_keys:
        await cache_delete(key)


@router.delete("/history/{search_id}")
async def delete_history_item(
    search_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Permanently deletes a search history item along with all unreferenced papers,
    summaries, synthesis, PDF reports, and cached deep-dive entries.
    Guarded by authenticated user ownership.
    """
    cleanup = PersistenceService.delete_search_and_collect_cleanup(
        db=db,
        search_id=search_id,
        user_id=current_user.id,
    )
    if not cleanup:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Search history item not found")

    orphaned_pdfs = [cleanup["orphaned_pdf"]] if cleanup.get("orphaned_pdf") else []
    await purge_deleted_search_artifacts(
        deleted_papers=cleanup.get("deleted_papers") or [],
        orphaned_pdfs=orphaned_pdfs,
    )

    return {
        "status": "deleted",
        "search_id": str(search_id),
        "deleted_papers_count": len(cleanup.get("deleted_papers") or []),
    }


# ---------------------------------------------------------------------------
# Saved Papers / Bookmarks Endpoints
# ---------------------------------------------------------------------------

@router.get("/saved-papers")
def get_saved_papers(
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Returns all bookmarked papers for the authenticated user with summaries and metadata.
    """
    return PersistenceService.get_user_saved_papers(db, user_id=current_user.id, limit=limit)


@router.get("/saved-papers/urls")
def get_saved_paper_urls(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Returns the list of paper URLs saved by the authenticated user for rapid UI badge lookup.
    """
    return PersistenceService.get_saved_paper_urls(db, user_id=current_user.id)


@router.post("/saved-papers/toggle")
def toggle_save_paper(
    payload: SavedPaperToggleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Toggles bookmark status of a paper for the authenticated user.
    If already bookmarked, it unsaves it; otherwise, saves it.
    """
    result = PersistenceService.toggle_saved_paper(
        db=db,
        user_id=current_user.id,
        paper_dict=payload.model_dump(),
        notes=payload.notes,
    )
    return result


@router.delete("/saved-papers/{identifier:path}")
def remove_saved_paper(
    identifier: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Removes a bookmarked paper by paper UUID or URL.
    """
    deleted = PersistenceService.remove_saved_paper(
        db=db,
        user_id=current_user.id,
        paper_identifier=identifier,
    )
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Saved paper not found")
    return {"status": "removed", "identifier": identifier}
