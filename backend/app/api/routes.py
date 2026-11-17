import os
import uuid
from typing import Optional
from fastapi import APIRouter, HTTPException, Query, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.models.schemas import (
    SearchRequest,
    SearchResponse,
    ChatMessageCreate,
    ChatMessageResponse,
)
from app.models.db_models import User
from app.agent.research_agent import ResearchAgent
from app.db.session import get_db
from app.services.persistence_service import PersistenceService
from app.services.chat_service import ChatService
from app.api.deps import get_current_user, get_optional_current_user

router = APIRouter()


@router.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    if len(request.query.strip()) < 3:
        raise HTTPException(400, "Query too short")

    user_id = current_user.id if current_user else None

    # Phase 1 + 2: fully async — query planned by LLM, papers summarised in parallel
    payload, pdf = await ResearchAgent.run_async(
        request.query,
        request.max_results,
        request.generate_pdf,
        db=db,
        user_id=user_id,
    )

    return {
        **payload,          # includes papers, query, optimized_query (Phase 2)
        "pdf_filename": pdf,
    }


@router.get("/download_pdf")
def download_pdf(filename: str = Query(...)):

    safe = os.path.basename(filename)
    path = os.path.join("data", safe)

    if not os.path.exists(path):
        raise HTTPException(404, "PDF not found")

    return FileResponse(path, media_type="application/pdf", filename=safe)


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


@router.post("/search/{search_id}/chat", response_model=ChatMessageResponse)
async def ask_followup_question(
    search_id: uuid.UUID,
    payload: ChatMessageCreate,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    """
    Phase 5: Conversational Working Memory Q&A endpoint.
    Answers follow-up research questions grounded strictly in the retrieved papers.
    """
    user_id = current_user.id if current_user else None
    return await ChatService.ask_question_async(
        db=db,
        search_id=search_id,
        user_message=payload.message,
        user_id=user_id,
    )


@router.get("/search/{search_id}/chat", response_model=list[ChatMessageResponse])
def get_search_chat_history(
    search_id: uuid.UUID,
    current_user: Optional[User] = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    """
    Returns the multi-turn conversation history for a given research session.
    """
    user_id = current_user.id if current_user else None
    return ChatService.get_chat_history(db, search_id, user_id=user_id)
