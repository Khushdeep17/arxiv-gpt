import hashlib
import re
import uuid
import logging
from datetime import datetime, timezone
from typing import List, Dict, Optional, Any
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.db_models import Paper, Summary, Search, SearchPaper, SavedPaper

logger = logging.getLogger(__name__)


def _truncate(val: Optional[str], max_len: int) -> Optional[str]:
    """Trim whitespace and bound VARCHAR inputs cleanly to match DB column limits."""
    if not isinstance(val, str):
        return val
    cleaned = val.strip()
    return cleaned[:max_len] if len(cleaned) > max_len else cleaned


def _format_utc_iso(dt: Optional[datetime]) -> str:
    """Return a timezone-aware UTC ISO-8601 string so clients format into local time (e.g. IST)."""
    if not dt:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat()

ARXIV_ID_PATTERN = re.compile(r"(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)", re.IGNORECASE)
OLD_ARXIV_ID_PATTERN = re.compile(r"(?:abs|pdf)/([a-z\-]+(?:\.[A-Z]{2})?/[0-9]{7}(?:v[0-9]+)?)", re.IGNORECASE)


def _is_fallback_summary(summary_obj: Dict[str, Any]) -> bool:
    """Detects degraded fallback stubs so failed LLM calls never poison the Postgres Summary cache."""
    if not isinstance(summary_obj, dict):
        return True
    has_structured = bool(
        summary_obj.get("key_contributions")
        or summary_obj.get("methods")
        or summary_obj.get("results")
    )
    if has_structured:
        return False
    why_text = str(summary_obj.get("why_it_matters") or "").strip()
    return why_text in (
        "Review the linked arXiv paper for complete methodology and experimental results.",
        "See paper.",
    )


class PersistenceService:
    @staticmethod
    def extract_arxiv_id(url: str) -> Optional[str]:
        """
        Extracts the canonical arXiv identifier from an abs or pdf URL.
        e.g., 'https://arxiv.org/pdf/1706.03762' -> '1706.03762'
        """
        if not url:
            return None

        match = ARXIV_ID_PATTERN.search(url)
        if match:
            # Strip version suffix (e.g. '1706.03762v1' -> '1706.03762') for canonical paper identity
            arxiv_id = match.group(1)
            return re.sub(r"v\d+$", "", arxiv_id)

        old_match = OLD_ARXIV_ID_PATTERN.search(url)
        if old_match:
            arxiv_id = old_match.group(1)
            return re.sub(r"v\d+$", "", arxiv_id)

        return None

    @staticmethod
    def find_paper(db: Session, url: str, arxiv_id: Optional[str] = None) -> Optional[Paper]:
        """
        Pure read-only query to find an existing paper by arXiv ID or URL without session mutation.
        """
        clean_url = url.strip()
        effective_arxiv_id = arxiv_id or PersistenceService.extract_arxiv_id(clean_url)

        if effective_arxiv_id:
            paper = db.scalar(select(Paper).where(Paper.arxiv_id == effective_arxiv_id))
            if paper:
                return paper

        if clean_url:
            return db.scalar(select(Paper).where(Paper.url == clean_url))

        return None

    @staticmethod
    def get_or_create_paper(db: Session, paper_data: Dict[str, Any]) -> Paper:
        """
        Finds an existing paper by arXiv ID or URL, or creates a new canonical record.
        Uses nested transaction savepoint to handle concurrent insertion collisions gracefully.
        """
        url = _truncate(paper_data.get("url", ""), 1024) or ""
        raw_arxiv_id = paper_data.get("arxiv_id") or PersistenceService.extract_arxiv_id(url)
        arxiv_id = _truncate(raw_arxiv_id, 64)

        paper = PersistenceService.find_paper(db, url=url, arxiv_id=arxiv_id)

        if paper:
            # Backfill missing metadata cleanly if newer fetch provides richer info
            if not paper.arxiv_id and arxiv_id:
                paper.arxiv_id = arxiv_id
            if (not paper.title or paper.title == "Untitled") and paper_data.get("title"):
                paper.title = _truncate(str(paper_data["title"]), 512) or "Untitled"
            if not paper.authors and paper_data.get("authors"):
                paper.authors = paper_data["authors"]
            if not paper.published and paper_data.get("published"):
                paper.published = _truncate(str(paper_data["published"]), 64)
            if not paper.category and paper_data.get("category"):
                paper.category = _truncate(str(paper_data["category"]), 64)
            if not paper.abstract:
                raw_abs = paper_data.get("abstract") or paper_data.get("summary")
                if isinstance(raw_abs, str) and raw_abs.strip():
                    paper.abstract = raw_abs
            return paper

        # Create fresh canonical paper record
        abstract_val = paper_data.get("abstract")
        if not abstract_val and isinstance(paper_data.get("summary"), str):
            abstract_val = paper_data.get("summary")

        new_paper = Paper(
            arxiv_id=arxiv_id,
            title=_truncate(str(paper_data.get("title") or "Untitled"), 512) or "Untitled",
            authors=paper_data.get("authors") or [],
            published=_truncate(paper_data.get("published"), 64) if paper_data.get("published") else None,
            category=_truncate(paper_data.get("category"), 64) if paper_data.get("category") else None,
            url=url,
            abstract=abstract_val,
        )

        from sqlalchemy.exc import IntegrityError
        try:
            with db.begin_nested():
                db.add(new_paper)
                db.flush()
                logger.info(f"Created canonical paper: arxiv_id={arxiv_id}, title='{new_paper.title[:40]}...'")
                return new_paper
        except IntegrityError:
            # Concurrent process inserted the same paper; re-fetch existing
            existing_paper = PersistenceService.find_paper(db, url=url, arxiv_id=arxiv_id)
            if existing_paper:
                return existing_paper
            raise

    @staticmethod
    def get_cached_summary(
        db: Session,
        paper_id: uuid.UUID,
        model_name: Optional[str] = None,
        prompt_version: Optional[str] = None,
    ) -> Optional[Summary]:
        """
        Retrieves a cached summary only if it matches the current model and prompt version.
        """
        target_model = model_name or settings.SUMMARY_MODEL_NAME
        target_version = prompt_version or settings.SUMMARY_PROMPT_VERSION

        return db.scalar(
            select(Summary).where(
                Summary.paper_id == paper_id,
                Summary.model_name == target_model,
                Summary.prompt_version == target_version,
            )
        )

    @staticmethod
    def save_summary(
        db: Session,
        paper_id: uuid.UUID,
        summary_data: Dict[str, Any],
        model_name: Optional[str] = None,
        prompt_version: Optional[str] = None,
    ) -> Summary:
        """
        Persists a structured 6-field summary for a paper, scoped by model and prompt version.
        Uses nested savepoint to handle concurrent inserts safely.
        """
        target_model = _truncate(model_name or settings.SUMMARY_MODEL_NAME, 128) or settings.SUMMARY_MODEL_NAME
        target_version = _truncate(prompt_version or settings.SUMMARY_PROMPT_VERSION, 64) or settings.SUMMARY_PROMPT_VERSION

        existing = db.scalar(
            select(Summary).where(
                Summary.paper_id == paper_id,
                Summary.model_name == target_model,
                Summary.prompt_version == target_version,
            )
        )

        if existing:
            existing.tldr = summary_data.get("tldr", existing.tldr)
            existing.key_contributions = summary_data.get("key_contributions", existing.key_contributions)
            existing.methods = summary_data.get("methods", existing.methods)
            existing.results = summary_data.get("results", existing.results)
            existing.why_it_matters = summary_data.get("why_it_matters", existing.why_it_matters)
            existing.citation = summary_data.get("citation", existing.citation)
            return existing

        summary = Summary(
            paper_id=paper_id,
            model_name=target_model,
            prompt_version=target_version,
            tldr=summary_data.get("tldr", ""),
            key_contributions=summary_data.get("key_contributions") or [],
            methods=summary_data.get("methods") or [],
            results=summary_data.get("results") or [],
            why_it_matters=summary_data.get("why_it_matters", ""),
            citation=summary_data.get("citation", ""),
        )

        from sqlalchemy.exc import IntegrityError
        try:
            with db.begin_nested():
                db.add(summary)
                db.flush()
                return summary
        except IntegrityError:
            existing = db.scalar(
                select(Summary).where(
                    Summary.paper_id == paper_id,
                    Summary.model_name == target_model,
                    Summary.prompt_version == target_version,
                )
            )
            if existing:
                return existing
            raise

    @staticmethod
    def record_search(
        db: Session,
        query: str,
        max_results: int,
        enriched_papers: List[Dict[str, Any]],
        pdf_filename: Optional[str] = None,
        optimized_query: Optional[str] = None,
        user_id: Optional[uuid.UUID] = None,
        synthesis: Optional[Dict[str, Any]] = None,
    ) -> Search:
        """
        Atomically records a search event and its ranked paper associations in PostgreSQL.
        Rolls back explicitly on any failure to prevent database corruption.
        """
        try:
            search = Search(
                user_id=user_id,
                query=_truncate(query, 512) or "",
                optimized_query=_truncate(optimized_query, 1024),
                max_results=max_results,
                pdf_filename=_truncate(pdf_filename, 255),
                synthesis=synthesis,
            )
            db.add(search)
            db.flush()

            for rank, paper_dict in enumerate(enriched_papers, start=1):
                paper = PersistenceService.get_or_create_paper(db, paper_dict)

                summary_obj = paper_dict.get("summary")
                if isinstance(summary_obj, dict) and not _is_fallback_summary(summary_obj):
                    prompt_ver = (
                        f"{settings.SUMMARY_PROMPT_VERSION}-full"
                        if paper_dict.get("analysis_source") == "full_pdf"
                        else settings.SUMMARY_PROMPT_VERSION
                    )
                    PersistenceService.save_summary(
                        db=db,
                        paper_id=paper.id,
                        summary_data=summary_obj,
                        model_name=settings.SUMMARY_MODEL_NAME,
                        prompt_version=prompt_ver,
                    )

                search_paper = SearchPaper(
                    search_id=search.id,
                    paper_id=paper.id,
                    rank=rank,
                )
                db.add(search_paper)

            db.commit()
            db.refresh(search)
            logger.info(f"Recorded search '{query}' with {len(enriched_papers)} papers (search_id={search.id})")
            return search
        except Exception as e:
            db.rollback()
            logger.error(f"Failed to record search in database: {e}")
            raise

    @staticmethod
    def _summary_to_dict(summary_row: Summary) -> Dict[str, Any]:
        return {
            "tldr": summary_row.tldr,
            "key_contributions": summary_row.key_contributions,
            "methods": summary_row.methods,
            "results": summary_row.results,
            "why_it_matters": summary_row.why_it_matters,
            "citation": summary_row.citation,
        }

    @staticmethod
    def _resolve_paper_summaries(p: Paper) -> tuple[Optional[Dict[str, Any]], str, Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """
        Resolves newest primary summary plus optional abstract/full-PDF versions from Paper.summaries
        deterministically so the UI can toggle between Abstract Scan and Deep Dive at zero extra cost.
        """
        if not p.summaries:
            return None, "abstract", None, None

        # Sort newest first so multiple prompt versions resolve deterministically
        ordered = sorted(
            p.summaries,
            key=lambda s: s.created_at or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )

        full_ver = f"{settings.SUMMARY_PROMPT_VERSION}-full"
        abs_ver = settings.SUMMARY_PROMPT_VERSION

        def _is_meaningful(row: Summary) -> bool:
            return bool(row.key_contributions or row.methods or row.results)

        full_match = (
            next((s for s in ordered if s.model_name == settings.SUMMARY_MODEL_NAME and s.prompt_version == full_ver and _is_meaningful(s)), None)
            or next((s for s in ordered if str(s.prompt_version).endswith("-full") and _is_meaningful(s)), None)
            or next((s for s in ordered if str(s.prompt_version).endswith("-full")), None)
        )

        abs_match = (
            next((s for s in ordered if s.model_name == settings.SUMMARY_MODEL_NAME and s.prompt_version == abs_ver and _is_meaningful(s)), None)
            or next((s for s in ordered if not str(s.prompt_version).endswith("-full") and _is_meaningful(s)), None)
            or next((s for s in ordered if not str(s.prompt_version).endswith("-full")), None)
        )

        full_dict = PersistenceService._summary_to_dict(full_match) if full_match else None
        abs_dict = PersistenceService._summary_to_dict(abs_match) if abs_match else None

        if full_dict is not None:
            return full_dict, "full_pdf", abs_dict, full_dict
        if abs_dict is not None:
            return abs_dict, "abstract", abs_dict, None

        fallback_dict = PersistenceService._summary_to_dict(ordered[0])
        fallback_src = "full_pdf" if str(ordered[0].prompt_version).endswith("-full") else "abstract"
        return fallback_dict, fallback_src, (None if fallback_src == "full_pdf" else fallback_dict), (fallback_dict if fallback_src == "full_pdf" else None)

    @staticmethod
    def get_recent_searches(
        db: Session,
        user_id: Optional[uuid.UUID] = None,
        limit: int = 20,
        allow_unscoped: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Returns recent searches scoped to a specific user.
        To prevent search query/history leakage across unauthenticated visitors,
        returns an empty list when user_id is None unless allow_unscoped=True is specified.
        """
        if user_id is None and not allow_unscoped:
            return []

        stmt = (
            select(Search)
            .options(
                selectinload(Search.search_papers)
                .selectinload(SearchPaper.paper)
                .selectinload(Paper.summaries)
            )
        )
        if user_id is not None:
            stmt = stmt.where(Search.user_id == user_id)

        stmt = stmt.order_by(Search.is_pinned.desc(), Search.created_at.desc()).limit(limit)
        searches = db.scalars(stmt).all()

        results = []
        for s in searches:
            papers_list = []
            for sp in s.search_papers:
                p = sp.paper
                summary_data, analysis_source, abs_summary, full_summary = PersistenceService._resolve_paper_summaries(p)

                papers_list.append({
                    "id": sp.rank,
                    "title": p.title,
                    "authors": p.authors,
                    "published": p.published or "",
                    "category": p.category or "",
                    "url": p.url,
                    "abstract": p.abstract or "",
                    "analysis_source": analysis_source,
                    "abstract_summary": abs_summary,
                    "full_summary": full_summary,
                    "summary": summary_data or {
                        "tldr": "",
                        "key_contributions": [],
                        "methods": [],
                        "results": [],
                        "why_it_matters": "",
                        "citation": "",
                    },
                })

            results.append({
                "id": str(s.id),
                "query": s.query,
                "title": s.title or s.query,
                "is_pinned": bool(s.is_pinned),
                "optimized_query": s.optimized_query,
                "timestamp": _format_utc_iso(s.created_at),
                "pdf_filename": s.pdf_filename,
                "synthesis": s.synthesis,
                "papers": papers_list,
            })

        return results

    @staticmethod
    def update_search(
        db: Session,
        search_id: uuid.UUID,
        user_id: uuid.UUID,
        title: Optional[str] = None,
        is_pinned: Optional[bool] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Updates metadata (custom renamed title, pinned status) for a user's search session.
        Enforces user ownership to prevent unauthorized tampering.
        """
        search = db.scalar(select(Search).where(Search.id == search_id, Search.user_id == user_id))
        if not search:
            return None

        if title is not None:
            clean_title = _truncate(title, 512)
            search.title = clean_title if clean_title else None
        if is_pinned is not None:
            search.is_pinned = is_pinned

        try:
            db.commit()
            db.refresh(search)
            return {
                "id": str(search.id),
                "query": search.query,
                "title": search.title or search.query,
                "is_pinned": bool(search.is_pinned),
                "timestamp": _format_utc_iso(search.created_at),
                "pdf_filename": search.pdf_filename,
                "synthesis": search.synthesis,
            }
        except Exception as exc:
            db.rollback()
            logger.error(f"Failed to update search {search_id}: {exc}")
            raise

    @staticmethod
    def update_search_synthesis(
        db: Session,
        search_id: uuid.UUID,
        synthesis: Dict[str, Any],
        pdf_filename: Optional[str] = None,
        user_id: Optional[uuid.UUID] = None,
    ) -> Optional[Search]:
        """
        Updates synthesis and optionally regenerated pdf_filename for an existing search.
        Enforces user ownership if user_id is provided.
        """
        stmt = select(Search).where(
            Search.id == search_id,
            Search.user_id == user_id if user_id is not None else Search.user_id.is_(None),
        )
        search = db.scalar(stmt)
        if not search:
            return None

        search.synthesis = synthesis
        if pdf_filename:
            search.pdf_filename = _truncate(pdf_filename, 255)

        try:
            db.commit()
            db.refresh(search)
            return search
        except Exception as exc:
            db.rollback()
            logger.error(f"Failed to update search synthesis {search_id}: {exc}")
            raise

    @staticmethod
    def update_search_pdf(
        db: Session,
        search_id: uuid.UUID,
        pdf_filename: str,
        user_id: Optional[uuid.UUID] = None,
    ) -> Optional[Search]:
        """
        Updates the pdf_filename for an existing search session.
        Enforces user ownership if user_id is provided.
        """
        stmt = select(Search).where(
            Search.id == search_id,
            Search.user_id == user_id if user_id is not None else Search.user_id.is_(None),
        )
        search = db.scalar(stmt)
        if not search:
            return None

        search.pdf_filename = _truncate(pdf_filename, 255)
        try:
            db.commit()
            db.refresh(search)
            return search
        except Exception as exc:
            db.rollback()
            logger.error(f"Failed to update search pdf {search_id}: {exc}")
            raise

    @staticmethod
    def build_deep_dive_cache_key(url_or_id: str) -> str:
        """Builds the deterministic Redis key used by full-PDF deep-dive caching."""
        canonical_id = PersistenceService.extract_arxiv_id(url_or_id) or url_or_id.strip()
        full_prompt_version = f"{settings.SUMMARY_PROMPT_VERSION}-full"
        digest = hashlib.sha256(
            f"{canonical_id}:{settings.SUMMARY_MODEL_NAME}:{full_prompt_version}".encode("utf-8")
        ).hexdigest()[:16]
        return f"cache:deep_dive:{digest}"

    @staticmethod
    def cleanup_orphaned_papers(
        db: Session,
        candidate_paper_ids: List[uuid.UUID],
    ) -> List[Dict[str, Optional[str]]]:
        """
        Deletes canonical Paper rows (and cascades to all associated Summary rows)
        that are no longer referenced by any SearchPaper or SavedPaper.
        Returns metadata for each deleted paper so callers can purge Redis caches.
        """
        unique_ids = list(dict.fromkeys(pid for pid in candidate_paper_ids if pid is not None))
        if not unique_ids:
            return []

        still_in_searches = set(
            db.scalars(
                select(SearchPaper.paper_id).where(SearchPaper.paper_id.in_(unique_ids))
            ).all()
        )
        still_saved = set(
            db.scalars(
                select(SavedPaper.paper_id).where(SavedPaper.paper_id.in_(unique_ids))
            ).all()
        )
        orphan_ids = [
            pid for pid in unique_ids
            if pid not in still_in_searches and pid not in still_saved
        ]
        if not orphan_ids:
            return []

        orphaned_papers = db.scalars(
            select(Paper)
            .options(selectinload(Paper.summaries))
            .where(Paper.id.in_(orphan_ids))
        ).all()

        deleted_meta: List[Dict[str, Optional[str]]] = []
        for paper in orphaned_papers:
            deleted_meta.append({"url": paper.url, "arxiv_id": paper.arxiv_id})
            # ORM delete triggers Paper.summaries cascade even when SQLite FK pragma is off
            db.delete(paper)

        db.flush()
        return deleted_meta

    @staticmethod
    def get_referenced_pdfs(db: Session, pdf_filenames: List[Optional[str]]) -> set[str]:
        """Batch-check which filenames from candidate list are still referenced by any Search."""
        names = list(dict.fromkeys(name for name in pdf_filenames if name))
        if not names:
            return set()
        return set(
            db.scalars(
                select(Search.pdf_filename)
                .where(Search.pdf_filename.in_(names))
                .distinct()
            ).all()
        )

    @staticmethod
    def is_pdf_referenced(db: Session, pdf_filename: Optional[str]) -> bool:
        """Returns True if any remaining Search record references pdf_filename."""
        if not pdf_filename:
            return False
        return (
            db.scalar(
                select(Search.id).where(Search.pdf_filename == pdf_filename).limit(1)
            )
            is not None
        )

    @staticmethod
    def delete_search_and_collect_cleanup(
        db: Session,
        search_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Optional[Dict[str, Any]]:
        """
        Permanently deletes a user's search session, its associations, synthesis,
        and any Paper + Summary rows no longer referenced by other searches or SavedPapers.
        """
        search = db.scalar(
            select(Search)
            .options(selectinload(Search.search_papers))
            .where(Search.id == search_id, Search.user_id == user_id)
        )
        if not search:
            return None

        candidate_paper_ids = [sp.paper_id for sp in search.search_papers]
        pdf_filename = search.pdf_filename

        try:
            db.delete(search)
            db.flush()

            deleted_papers = PersistenceService.cleanup_orphaned_papers(db, candidate_paper_ids)
            orphaned_pdf = (
                pdf_filename
                if (pdf_filename and not PersistenceService.is_pdf_referenced(db, pdf_filename))
                else None
            )

            db.commit()
            logger.info(
                "Permanently deleted search session %s for user %s (removed %d orphaned papers/summaries)",
                search_id,
                user_id,
                len(deleted_papers),
            )
            return {
                "deleted_papers": deleted_papers,
                "orphaned_pdf": orphaned_pdf,
            }
        except Exception as exc:
            db.rollback()
            logger.error(f"Failed to delete search session {search_id}: {exc}")
            raise

    @staticmethod
    def delete_search(
        db: Session,
        search_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """
        Permanently deletes a search session, cascades to related associations,
        and prunes orphaned papers and summaries.
        """
        return PersistenceService.delete_search_and_collect_cleanup(
            db=db,
            search_id=search_id,
            user_id=user_id,
        ) is not None

    @staticmethod
    def delete_user_with_cleanup(
        db: Session,
        user: Any,
    ) -> Dict[str, Any]:
        """
        Deletes a user account (cascading searches & saved papers) and cleans up
        all resulting orphaned papers, summaries, and unreferenced PDFs.
        """
        user_searches = db.scalars(
            select(Search)
            .options(selectinload(Search.search_papers))
            .where(Search.user_id == user.id)
        ).all()
        user_saved = db.scalars(
            select(SavedPaper).where(SavedPaper.user_id == user.id)
        ).all()

        candidate_paper_ids = [
            sp.paper_id for s in user_searches for sp in s.search_papers
        ] + [sp.paper_id for sp in user_saved]
        candidate_pdfs = list(dict.fromkeys(s.pdf_filename for s in user_searches if s.pdf_filename))

        try:
            db.delete(user)
            db.flush()

            deleted_papers = PersistenceService.cleanup_orphaned_papers(db, candidate_paper_ids)
            referenced_pdfs = PersistenceService.get_referenced_pdfs(db, candidate_pdfs)
            orphaned_pdfs = [pdf for pdf in candidate_pdfs if pdf not in referenced_pdfs]
            db.commit()
            return {
                "deleted_papers": deleted_papers,
                "orphaned_pdfs": orphaned_pdfs,
            }
        except Exception:
            db.rollback()
            raise

    # ---------------------------------------------------------------------------
    # Saved Papers / Bookmarking Operations
    # ---------------------------------------------------------------------------

    @staticmethod
    def toggle_saved_paper(
        db: Session,
        user_id: uuid.UUID,
        paper_dict: Dict[str, Any],
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Toggles bookmark status of a paper for a user.
        If already saved, un-saves it; if not saved, saves it.
        Returns {"is_saved": bool, "paper_id": str, "url": str}
        """
        paper = PersistenceService.get_or_create_paper(db, paper_dict)

        existing = db.scalar(
            select(SavedPaper).where(
                SavedPaper.user_id == user_id,
                SavedPaper.paper_id == paper.id,
            )
        )

        paper_id_str = str(paper.id)
        paper_url = paper.url

        if existing:
            db.delete(existing)
            db.commit()
            return {"is_saved": False, "paper_id": paper_id_str, "url": paper_url}

        from sqlalchemy.exc import IntegrityError
        saved = SavedPaper(
            user_id=user_id,
            paper_id=paper.id,
            notes=notes,
        )
        try:
            with db.begin_nested():
                db.add(saved)
                db.flush()
            db.commit()
        except IntegrityError:
            # Savepoint rolled back duplicate bookmark; clean up outer transaction safely
            db.rollback()
        return {"is_saved": True, "paper_id": paper_id_str, "url": paper_url}

    @staticmethod
    def remove_saved_paper(
        db: Session,
        user_id: uuid.UUID,
        paper_identifier: str,
    ) -> bool:
        """
        Removes a saved paper by UUID or by arXiv URL.
        """
        stmt = select(SavedPaper).where(SavedPaper.user_id == user_id)
        try:
            target_uuid = uuid.UUID(paper_identifier)
            stmt = stmt.where((SavedPaper.id == target_uuid) | (SavedPaper.paper_id == target_uuid))
        except (ValueError, AttributeError):
            paper = db.scalar(select(Paper).where(Paper.url == paper_identifier))
            if not paper:
                return False
            stmt = stmt.where(SavedPaper.paper_id == paper.id)

        saved = db.scalar(stmt)
        if not saved:
            return False

        db.delete(saved)
        db.commit()
        return True

    @staticmethod
    def get_user_saved_papers(
        db: Session,
        user_id: uuid.UUID,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        Returns all bookmarked papers for a user, ordered by saved_at DESC.
        """
        stmt = (
            select(SavedPaper)
            .options(
                selectinload(SavedPaper.paper).selectinload(Paper.summaries)
            )
            .where(SavedPaper.user_id == user_id)
            .order_by(SavedPaper.saved_at.desc())
            .limit(limit)
        )
        saved_items = db.scalars(stmt).all()

        results = []
        for sp in saved_items:
            p = sp.paper
            if not p:
                continue

            summary_data, analysis_source, abs_summary, full_summary = PersistenceService._resolve_paper_summaries(p)

            results.append({
                "saved_id": str(sp.id),
                "paper_id": str(p.id),
                "title": p.title,
                "authors": p.authors,
                "published": p.published or "",
                "category": p.category or "",
                "url": p.url,
                "abstract": p.abstract or "",
                "analysis_source": analysis_source,
                "abstract_summary": abs_summary,
                "full_summary": full_summary,
                "arxiv_id": p.arxiv_id or PersistenceService.extract_arxiv_id(p.url),
                "notes": sp.notes,
                "saved_at": _format_utc_iso(sp.saved_at),
                "summary": summary_data or {
                    "tldr": "",
                    "key_contributions": [],
                    "methods": [],
                    "results": [],
                    "why_it_matters": "",
                    "citation": "",
                },
            })

        return results

    @staticmethod
    def get_saved_paper_urls(db: Session, user_id: uuid.UUID) -> List[str]:
        """Returns set/list of URLs of papers saved by the user."""
        stmt = (
            select(Paper.url)
            .join(SavedPaper, SavedPaper.paper_id == Paper.id)
            .where(SavedPaper.user_id == user_id)
        )
        return list(db.scalars(stmt).all())

