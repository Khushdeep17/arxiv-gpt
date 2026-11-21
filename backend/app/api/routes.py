import os
import uuid
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, Depends, status
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy.orm import Session

from app.models.schemas import (
    SearchRequest,
    SearchResponse,
    SynthesizeRequest,
    SynthesizeResponse,
    GeneratePdfRequest,
    GeneratePdfResponse,
    ResearchJobSubmitResponse,
    ResearchJobStatusResponse,
    HistoryItemUpdate,
    SavedPaperToggleRequest,
)
from app.models.db_models import User
from app.agent.research_agent import ResearchAgent
from app.db.session import get_db
from app.services.persistence_service import PersistenceService
from app.services.job_service import JobService
from app.services.synthesis_service import SynthesisService
from app.services.pdf_service import PDFService
from app.api.deps import get_current_user, get_optional_current_user
from app.core.rate_limit import rate_limit

router = APIRouter()


# ---------------------------------------------------------------------------
# SDE Milestone 2: Asynchronous Job Decoupling & Server-Sent Events (SSE)
# ---------------------------------------------------------------------------

@router.post(
    "/api/v1/research/jobs",
    response_model=ResearchJobSubmitResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit(guest_limit=3, user_limit=8, window_seconds=60))],
)
@router.post(
    "/research/jobs",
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

    job = JobService.submit_job(
        query=request.query,
        max_results=request.max_results,
        generate_pdf=request.generate_pdf,
        generate_synthesis=request.generate_synthesis,
        user_id=user_id,
    )
    return job


@router.get("/api/v1/research/jobs/{job_id}/stream")
@router.get("/research/jobs/{job_id}/stream")
async def stream_job_events(job_id: str):
    """
    Server-Sent Events (SSE) endpoint providing real-time stage progression updates:
    PLANNING -> FETCHING -> EVALUATING -> SUMMARIZING -> SYNTHESIZING -> COMPLETE.
    """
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
@router.get(
    "/research/jobs/{job_id}",
    response_model=ResearchJobStatusResponse,
)
async def get_job_status(job_id: str):
    """
    Retrieves the current state and results for an asynchronous research job.
    """
    job = await JobService.get_job(job_id)
    if not job:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Research job not found")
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

    # Fully async state graph execution
    payload, pdf = await ResearchAgent.run_async(
        request.query,
        request.max_results,
        request.generate_pdf,
        generate_synthesis=request.generate_synthesis,
        db=db,
        user_id=user_id,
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
@router.post(
    "/research/synthesize",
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
            pdf_filename = PDFService.generate(
                query=request.query,
                papers=request.papers,
                synthesis=synthesis,
            )
        except Exception as exc:
            pass

    if request.search_id:
        user_id = current_user.id if current_user else None
        PersistenceService.update_search_synthesis(
            db=db,
            search_id=request.search_id,
            synthesis=synthesis,
            pdf_filename=pdf_filename,
            user_id=user_id,
        )

    return {
        "synthesis": synthesis,
        "pdf_filename": pdf_filename,
    }


@router.post("/api/v1/research/pdf", response_model=GeneratePdfResponse)
@router.post("/research/pdf", response_model=GeneratePdfResponse)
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

    if request.search_id:
        user_id = current_user.id if current_user else None
        PersistenceService.update_search_pdf(
            db=db,
            search_id=request.search_id,
            pdf_filename=pdf_filename,
            user_id=user_id,
        )

    return {"pdf_filename": pdf_filename}


@router.get("/download_pdf")
@router.get("/api/v1/download_pdf")
def download_pdf(filename: str = Query(...)):
    safe = os.path.basename(filename)
    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    candidates = [
        os.path.join("data", safe),
        os.path.join("arxiv-gpt", "data", safe),
        os.path.join("arxiv-gpt", "backend", "data", safe),
        os.path.join(base_dir, "data", safe),
        os.path.join(os.path.dirname(base_dir), "data", safe),
    ]
    path = None
    for c in candidates:
        if os.path.exists(c):
            path = c
            break

    if not path:
        raise HTTPException(404, "PDF not found")

    return FileResponse(
        path,
        media_type="application/pdf",
        filename=safe,
        headers={
            "Content-Disposition": f'attachment; filename="{safe}"',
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


@router.delete("/history/{search_id}")
def delete_history_item(
    search_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Permanently deletes a search history item and its associated chat messages.
    Guarded by authenticated user ownership.
    """
    deleted = PersistenceService.delete_search(
        db=db,
        search_id=search_id,
        user_id=current_user.id,
    )
    if not deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Search history item not found")
    return {"status": "deleted", "search_id": str(search_id)}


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


@router.delete("/saved-papers/{identifier}")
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
