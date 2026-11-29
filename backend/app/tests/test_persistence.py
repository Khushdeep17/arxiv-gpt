import os
import unittest
import uuid
from unittest.mock import patch, MagicMock
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.exc import IntegrityError

from app.db.base import Base
from app.models.db_models import User, Paper, Summary, Search, SearchPaper, SavedPaper
from app.services.persistence_service import PersistenceService
from app.agent.research_agent import ResearchAgent
from app.tests.db_test_utils import create_test_engine, safe_clean_test_tables, safe_teardown_test_db


class TestPersistence(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Creates an isolated test engine (defaults to SQLite in-memory, or validated arxiv_gpt_test)
        cls.engine = None
        cls.SessionLocal = None
        engine = create_test_engine()
        cls.engine = engine
        try:
            Base.metadata.create_all(engine)
            cls.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        except Exception:
            try:
                engine.dispose()
            except Exception:
                pass
            cls.engine = None
            raise

    @classmethod
    def tearDownClass(cls):
        if cls.engine is not None:
            safe_teardown_test_db(cls.engine)

    def setUp(self):
        self.db: Session = self.SessionLocal()

    def tearDown(self):
        try:
            if hasattr(self, "db") and self.db is not None:
                safe_clean_test_tables(self.db, self.engine)
        finally:
            if hasattr(self, "db") and self.db is not None:
                self.db.close()

    def test_paper_deduplication_by_arxiv_id_and_url(self):
        paper_data1 = {
            "title": "Attention Is All You Need",
            "authors": ["Ashish Vaswani", "Noam Shazeer"],
            "published": "2017-06-12",
            "category": "cs.CL",
            "url": "https://arxiv.org/abs/1706.03762v1",
            "summary": "The dominant sequence transduction models...",
        }
        paper1 = PersistenceService.get_or_create_paper(self.db, paper_data1)
        self.db.commit()

        self.assertIsNotNone(paper1.id)
        self.assertEqual(paper1.arxiv_id, "1706.03762")

        # Second paper with same canonical arxiv_id but different url version
        paper_data2 = {
            "title": "Attention Is All You Need (Updated)",
            "authors": ["Ashish Vaswani", "Noam Shazeer"],
            "published": "2017-06-12",
            "category": "cs.CL",
            "url": "https://arxiv.org/pdf/1706.03762",
            "summary": "Abstract content",
        }
        paper2 = PersistenceService.get_or_create_paper(self.db, paper_data2)
        self.db.commit()

        self.assertEqual(paper1.id, paper2.id)

        # Confirm only one paper in DB
        papers_count = len(self.db.scalars(select(Paper)).all())
        self.assertEqual(papers_count, 1)

    def test_summary_persistence_and_version_scoped_reuse(self):
        paper = Paper(
            title="Transformer Paper",
            url="https://arxiv.org/abs/1706.03762",
            arxiv_id="1706.03762",
            authors=["Vaswani et al."],
        )
        self.db.add(paper)
        self.db.commit()

        summary_data = {
            "tldr": "Introduces Transformer architecture.",
            "key_contributions": ["Self-attention mechanism", "Replaces recurrent layers"],
            "methods": ["Multi-head attention", "Positional encoding"],
            "results": ["State-of-the-art BLEU score"],
            "why_it_matters": "Foundation for modern LLMs.",
            "citation": "Vaswani et al., 2017",
        }

        # Save under model openai/gpt-oss-120b and version v1.0
        saved_summary = PersistenceService.save_summary(
            self.db,
            paper_id=paper.id,
            summary_data=summary_data,
            model_name="openai/gpt-oss-120b",
            prompt_version="v1.0",
        )
        self.db.commit()

        self.assertIsNotNone(saved_summary.id)

        # Compatible lookup matches
        cached = PersistenceService.get_cached_summary(
            self.db,
            paper_id=paper.id,
            model_name="openai/gpt-oss-120b",
            prompt_version="v1.0",
        )
        self.assertIsNotNone(cached)
        self.assertEqual(cached.tldr, "Introduces Transformer architecture.")

        # Incompatible prompt version returns None (prevents stale summary reuse across prompt upgrades)
        incompatible_version = PersistenceService.get_cached_summary(
            self.db,
            paper_id=paper.id,
            model_name="openai/gpt-oss-120b",
            prompt_version="v2.0",
        )
        self.assertIsNone(incompatible_version)

        # Incompatible model returns None
        incompatible_model = PersistenceService.get_cached_summary(
            self.db,
            paper_id=paper.id,
            model_name="llama-3-8b",
            prompt_version="v1.0",
        )
        self.assertIsNone(incompatible_model)

    def test_search_and_ranked_paper_associations(self):
        papers_data = [
            {
                "title": f"Paper {i}",
                "url": f"https://arxiv.org/abs/2601.0000{i}",
                "authors": [f"Author {i}"],
                "published": "2026-01-01",
                "category": "cs.AI",
                "summary": {
                    "tldr": f"TLDR {i}",
                    "key_contributions": [f"Contribution {i}"],
                    "methods": [f"Method {i}"],
                    "results": [f"Result {i}"],
                    "why_it_matters": f"Why {i}",
                    "citation": f"Author {i}, 2026",
                },
            }
            for i in range(1, 4)
        ]

        search = PersistenceService.record_search(
            db=self.db,
            query="artificial intelligence",
            max_results=3,
            enriched_papers=papers_data,
            pdf_filename="arxiv_gpt_ai.pdf",
        )

        self.assertIsNotNone(search.id)
        self.assertEqual(search.query, "artificial intelligence")
        self.assertEqual(len(search.search_papers), 3)

        # Verify ranks are ordered 1, 2, 3
        ranks = [sp.rank for sp in search.search_papers]
        self.assertEqual(ranks, [1, 2, 3])

        # Security check: unauthenticated search retrieval returns empty list by default
        unscoped_blocked = PersistenceService.get_recent_searches(self.db, limit=10)
        self.assertEqual(unscoped_blocked, [])

        # Internal/admin retrieval with allow_unscoped=True returns the recent search
        recent = PersistenceService.get_recent_searches(self.db, limit=10, allow_unscoped=True)
        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["query"], "artificial intelligence")
        self.assertEqual(recent[0]["pdf_filename"], "arxiv_gpt_ai.pdf")
        self.assertEqual(len(recent[0]["papers"]), 3)
        self.assertEqual(recent[0]["papers"][0]["title"], "Paper 1")
        self.assertEqual(recent[0]["papers"][0]["summary"]["tldr"], "TLDR 1")


    def test_database_rollback_on_failure(self):
        # Force a failure during search recording to verify complete rollback
        with patch.object(self.db, "flush", side_effect=RuntimeError("Simulated database failure")):
            with self.assertRaises(RuntimeError):
                PersistenceService.record_search(
                    db=self.db,
                    query="failed query",
                    max_results=3,
                    enriched_papers=[{"title": "P", "url": "https://arxiv.org/abs/1"}],
                )

        # Verify no orphan search was committed
        searches = self.db.scalars(select(Search)).all()
        self.assertEqual(len(searches), 0)

    def test_unique_constraints_enforced(self):
        # SearchPaper unique constraint (search_id, paper_id)
        search = Search(query="test query")
        paper = Paper(title="Unique Paper", url="https://arxiv.org/abs/2601.99999")
        self.db.add_all([search, paper])
        self.db.commit()

        sp1 = SearchPaper(search_id=search.id, paper_id=paper.id, rank=1)
        self.db.add(sp1)
        self.db.commit()

        sp2 = SearchPaper(search_id=search.id, paper_id=paper.id, rank=2)
        self.db.add(sp2)
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

    @patch("app.services.arxiv_service.ArxivService.fetch_papers_async")
    @patch("app.services.summarizer_service.SummarizerService.summarize")
    def test_research_agent_cache_hit_returns_cached_and_does_not_call_summarizer(self, mock_summarize, mock_fetch_async):
        """
        Regression Test 1: Cache hit returns the cached summary from the database
        and SummarizerService.summarize is NOT called.
        (Phase 2: agent uses fetch_papers_async; mock must be a coroutine returning (papers, oq).)
        """
        import asyncio

        # Pre-populate paper and summary in DB
        paper_url = "https://arxiv.org/abs/1706.03762"
        paper = Paper(title="Attention Is All You Need", url=paper_url, arxiv_id="1706.03762", authors=["Vaswani"])
        self.db.add(paper)
        self.db.flush()

        PersistenceService.save_summary(
            self.db,
            paper_id=paper.id,
            summary_data={
                "tldr": "Cached TLDR from DB",
                "key_contributions": ["Contribution"],
                "methods": ["Method"],
                "results": ["Result"],
                "why_it_matters": "Matters",
                "citation": "Vaswani 2017",
            },
        )
        self.db.commit()

        async def _fake_fetch(query, max_results=5):
            return (
                [{
                    "title": "Attention Is All You Need",
                    "url": paper_url,
                    "authors": ["Vaswani"],
                    "published": "2017-06-12",
                    "category": "cs.CL",
                    "summary": "Raw abstract",
                }],
                '("transformers") AND (cat:cs.CL)',
            )

        mock_fetch_async.side_effect = _fake_fetch

        # Run ResearchAgent with DB session
        result, _ = ResearchAgent.run("transformers", max_results=1, db=self.db)

        # SummarizerService.summarize should NOT have been called because cached summary was reused!
        self.assertEqual(mock_summarize.call_count, 0)
        self.assertEqual(len(result["papers"]), 1)
        self.assertEqual(result["papers"][0]["summary"]["tldr"], "Cached TLDR from DB")

    @patch("app.services.arxiv_service.ArxivService.fetch_papers_async")
    @patch("app.services.summarizer_service.SummarizerService.summarize_async")
    def test_research_agent_cache_miss_calls_summarizer_exactly_once(self, mock_summarize_async, mock_fetch_async):
        """
        Regression Test 2: Cache miss calls SummarizerService.summarize_async exactly once.
        (Phase 2: agent uses fetch_papers_async; both mocks must be coroutines.)
        """
        generated_summary = {
            "tldr": "Fresh LLM summary for uncached paper",
            "key_contributions": ["Novel finding"],
            "methods": ["New method"],
            "results": ["Promising result"],
            "why_it_matters": "Extends previous work",
            "citation": "Author et al., 2026",
        }

        async def _fake_summarize(paper):
            return generated_summary

        mock_summarize_async.side_effect = _fake_summarize

        async def _fake_fetch(query, max_results=5):
            return (
                [{
                    "title": "Brand New Uncached Paper",
                    "url": "https://arxiv.org/abs/2601.99999",
                    "authors": ["Author"],
                    "published": "2026-01-01",
                    "category": "cs.AI",
                    "summary": "Abstract of the brand new paper",
                }],
                '("uncached query") AND (cat:cs.AI)',
            )

        mock_fetch_async.side_effect = _fake_fetch

        result, _ = ResearchAgent.run("uncached query", max_results=1, db=self.db)

        # summarize_async must be called exactly once (cache miss → one LLM call)
        self.assertEqual(mock_summarize_async.call_count, 1)
        self.assertEqual(len(result["papers"]), 1)
        self.assertEqual(result["papers"][0]["summary"]["tldr"], "Fresh LLM summary for uncached paper")

    @patch("app.services.persistence_service.PersistenceService.find_paper")
    @patch("app.services.arxiv_service.ArxivService.fetch_papers_async")
    @patch("app.services.summarizer_service.SummarizerService.summarize_async")
    def test_research_agent_database_lookup_failure_calls_summarizer_exactly_once(
        self, mock_summarize_async, mock_fetch_async, mock_find_paper
    ):
        """
        Regression Test 3: If database lookup fails with an exception, fallback
        preserves operation and calls SummarizerService.summarize_async exactly once.
        (Phase 2: agent uses fetch_papers_async; both mocks must be coroutines.)
        """
        mock_find_paper.side_effect = RuntimeError("Simulated database connection failure")

        fallback_summary = {
            "tldr": "Fallback summary after DB lookup error",
            "key_contributions": ["Fallback contribution"],
            "methods": ["Fallback method"],
            "results": ["Fallback result"],
            "why_it_matters": "System remained resilient",
            "citation": "Resilient et al., 2026",
        }

        async def _fake_summarize(paper):
            return fallback_summary

        mock_summarize_async.side_effect = _fake_summarize

        async def _fake_fetch(query, max_results=5):
            return (
                [{
                    "title": "Paper Handled During DB Glitch",
                    "url": "https://arxiv.org/abs/2601.88888",
                    "authors": ["Resilient"],
                    "published": "2026-01-02",
                    "category": "cs.SE",
                    "summary": "Abstract during failure",
                }],
                '("failure recovery") AND (cat:cs.AI)',
            )

        mock_fetch_async.side_effect = _fake_fetch

        result, _ = ResearchAgent.run("failure recovery query", max_results=1, db=self.db)

        # summarize_async must be called exactly once even when DB lookup fails
        self.assertEqual(mock_summarize_async.call_count, 1)
        self.assertEqual(len(result["papers"]), 1)
        self.assertEqual(result["papers"][0]["summary"]["tldr"], "Fallback summary after DB lookup error")

    @patch("app.services.pdf_service.PDFService.generate")
    @patch("app.services.arxiv_service.ArxivService.fetch_papers_async")
    @patch("app.services.summarizer_service.SummarizerService.summarize_async")
    def test_research_agent_output_shape_remains_unchanged(
        self, mock_summarize_async, mock_fetch_async, mock_generate_pdf
    ):
        """
        Regression Test 4: Research output shape is correct (Phase 2 adds optimized_query).
        (Phase 2: agent uses fetch_papers_async; both mocks must be coroutines.)
        """
        sample_summary = {
            "tldr": "Output shape test summary",
            "key_contributions": ["Point 1", "Point 2"],
            "methods": ["Method A"],
            "results": ["Result B"],
            "why_it_matters": "Shape consistency",
            "citation": "Author et al., 2026",
        }

        async def _fake_summarize(paper):
            return sample_summary

        mock_summarize_async.side_effect = _fake_summarize
        mock_generate_pdf.return_value = "report_shape_test.pdf"

        async def _fake_fetch(query, max_results=5):
            return (
                [{
                    "title": "Shape Test Paper",
                    "url": "https://arxiv.org/abs/2601.77777",
                    "authors": ["Author One", "Author Two"],
                    "published": "2026-01-03",
                    "category": "cs.LG",
                    "summary": "Abstract for shape test",
                }],
                '("shape query") AND (cat:cs.LG)',
            )

        mock_fetch_async.side_effect = _fake_fetch

        # Case A: generate_pdf=False
        result_no_pdf, pdf_no = ResearchAgent.run("shape query", max_results=1, generate_pdf=False, db=self.db)
        self.assertIsNone(pdf_no)
        self.assertIn("search_id", result_no_pdf)
        self.assertIn("papers", result_no_pdf)
        self.assertIn("query", result_no_pdf)
        self.assertIn("optimized_query", result_no_pdf)
        self.assertIn("synthesis", result_no_pdf)
        self.assertIn("execution_trace", result_no_pdf)
        self.assertEqual(result_no_pdf["query"], "shape query")
        self.assertEqual(len(result_no_pdf["papers"]), 1)

        paper_obj = result_no_pdf["papers"][0]
        expected_paper_keys = {
            "title",
            "authors",
            "published",
            "category",
            "url",
            "summary",
            "abstract",
            "analysis_source",
        }
        self.assertEqual(set(paper_obj.keys()), expected_paper_keys)

        expected_summary_keys = {"tldr", "key_contributions", "methods", "results", "why_it_matters", "citation"}
        self.assertEqual(set(paper_obj["summary"].keys()), expected_summary_keys)

        # Case B: generate_pdf=True
        result_with_pdf, pdf_yes = ResearchAgent.run("shape query", max_results=1, generate_pdf=True, db=self.db)
        self.assertEqual(pdf_yes, "report_shape_test.pdf")
        self.assertEqual(set(result_with_pdf.keys()), {"search_id", "papers", "query", "optimized_query", "synthesis", "execution_trace"})

    def test_recent_searches_timestamp_includes_utc_timezone(self):
        test_user_id = uuid.uuid4()
        from app.models.db_models import User
        from app.core.security import hash_password

        user = User(
            id=test_user_id,
            email="tz_test@example.com",
            hashed_password=hash_password("Password123!"),
            is_active=True,
        )
        self.db.add(user)
        self.db.commit()

        PersistenceService.record_search(
            db=self.db,
            query="timezone iso test",
            max_results=1,
            enriched_papers=[],
            user_id=test_user_id,
        )
        recent = PersistenceService.get_recent_searches(self.db, user_id=test_user_id, limit=1)
        self.assertEqual(len(recent), 1)
        self.assertTrue(recent[0]["timestamp"].endswith("+00:00"))

    @patch("app.services.arxiv_service.ArxivService.fetch_papers_async")
    @patch("app.services.summarizer_service.SummarizerService.summarize_async")
    def test_degraded_fallback_summary_not_poisoned_and_heals_legacy_empty_row(
        self, mock_summarize_async, mock_fetch_async
    ):
        # 1. Poisoned empty DB row should be bypassed and overwritten when fresh LLM succeeds
        paper_url = "https://arxiv.org/pdf/2211.12853v2"
        paper = Paper(
            title="BAD-NeRF",
            url=paper_url,
            arxiv_id="2211.12853",
            authors=["Peng Wang"],
        )
        self.db.add(paper)
        self.db.flush()

        PersistenceService.save_summary(
            self.db,
            paper_id=paper.id,
            summary_data={
                "tldr": "Old degraded abstract stub.",
                "key_contributions": [],
                "methods": [],
                "results": [],
                "why_it_matters": "Review the linked arXiv paper for complete methodology and experimental results.",
                "citation": "Wang et al., 2022",
            },
        )
        self.db.commit()

        mock_fetch_async.return_value = (
            [{
                "title": "BAD-NeRF",
                "url": paper_url,
                "authors": ["Peng Wang"],
                "published": "2022-11-23",
                "category": "cs.CV",
                "summary": "Raw abstract",
            }],
            '("NeRF") AND (cat:cs.CV)',
        )
        mock_summarize_async.return_value = {
            "tldr": "Fresh structured BAD-NeRF summary.",
            "key_contributions": ["Joint bundle adjustment for motion-blurred NeRFs"],
            "methods": ["Physical camera trajectory optimization"],
            "results": ["+4.1 dB PSNR on real deblur benchmarks"],
            "why_it_matters": "Enables crisp 3D reconstruction from blurry handheld shots.",
            "citation": "Wang et al., 2022",
        }

        result, _ = ResearchAgent.run("Neural Radiance Fields", max_results=1, db=self.db)
        self.assertEqual(mock_summarize_async.call_count, 1)
        self.assertEqual(result["papers"][0]["summary"]["tldr"], "Fresh structured BAD-NeRF summary.")

        # 2. Recording a fallback stub must NOT write into Summary cache
        fallback_paper = {
            "title": "Transient Rate Limited Paper",
            "url": "https://arxiv.org/pdf/2501.55555v1",
            "authors": ["Jane Doe"],
            "summary": {
                "tldr": "Fallback truncated abstract.",
                "key_contributions": [],
                "methods": [],
                "results": [],
                "why_it_matters": "Review the linked arXiv paper for complete methodology and experimental results.",
                "citation": "Doe et al., 2025",
            },
        }
        PersistenceService.record_search(
            db=self.db,
            query="fallback guard test",
            max_results=1,
            enriched_papers=[fallback_paper],
        )
        created = PersistenceService.find_paper(self.db, url=fallback_paper["url"])
        self.assertIsNotNone(created)
        self.assertIsNone(PersistenceService.get_cached_summary(self.db, paper_id=created.id))

    def test_alembic_migrations_upgrade_end_to_end_and_clean_degraded_rows(self):
        import tempfile
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import create_engine, inspect, text
        from app.core.config import settings

        backend_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        ini_path = os.path.join(backend_dir, "alembic.ini")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_db = os.path.join(tmpdir, "mig_test.db").replace("\\", "/")
            db_url = f"sqlite:///{tmp_db}"
            cfg = Config(ini_path)

            with patch.object(settings, "DATABASE_URL", db_url):
                # Step 1: Migrate up to h8d94e67f525 (right before our hardening migration)
                command.upgrade(cfg, "h8d94e67f525")

                # Seed sample data: user with avatar_url, search, valid summary & degraded fallback summary
                eng = create_engine(db_url)
                with eng.begin() as conn:
                    uid = str(uuid.uuid4())
                    pid = str(uuid.uuid4())
                    bad_pid = str(uuid.uuid4())
                    sid_good = str(uuid.uuid4())
                    sid_bad = str(uuid.uuid4())
                    now_str = "2026-11-26 10:00:00"
                    conn.execute(
                        text(
                            "INSERT INTO users (id, email, hashed_password, avatar_url, is_active, created_at, updated_at) "
                            "VALUES (:id, 'mig@example.com', 'hash', 'https://old/avatar.png', 1, :dt, :dt)"
                        ),
                        {"id": uid, "dt": now_str},
                    )
                    conn.execute(
                        text(
                            "INSERT INTO papers (id, arxiv_id, title, authors, url, created_at, updated_at) "
                            "VALUES (:id, '2501.00001', 'Good Paper', '[\"A\"]', 'https://arxiv.org/pdf/2501.00001', :dt, :dt)"
                        ),
                        {"id": pid, "dt": now_str},
                    )
                    conn.execute(
                        text(
                            "INSERT INTO papers (id, arxiv_id, title, authors, url, created_at, updated_at) "
                            "VALUES (:id, '2501.00002', 'Bad Paper', '[\"B\"]', 'https://arxiv.org/pdf/2501.00002', :dt, :dt)"
                        ),
                        {"id": bad_pid, "dt": now_str},
                    )
                    conn.execute(
                        text(
                            "INSERT INTO summaries (id, paper_id, model_name, prompt_version, tldr, key_contributions, methods, results, why_it_matters, citation, created_at) "
                            "VALUES (:id, :pid, 'm', 'v2.0', 'Good TLDR', '[\"C1\"]', '[\"M1\"]', '[\"R1\"]', 'Strong impact', 'A, 2025', :dt)"
                        ),
                        {"id": sid_good, "pid": pid, "dt": now_str},
                    )
                    conn.execute(
                        text(
                            "INSERT INTO summaries (id, paper_id, model_name, prompt_version, tldr, key_contributions, methods, results, why_it_matters, citation, created_at) "
                            "VALUES (:id, :pid, 'm', 'v2.0', 'Fallback TLDR', '[]', '[]', '[]', 'Review the linked arXiv paper for complete methodology and experimental results.', 'B, 2025', :dt)"
                        ),
                        {"id": sid_bad, "pid": bad_pid, "dt": now_str},
                    )
                eng.dispose()

                # Step 2: Upgrade to i9e05f78a636 first to verify legacy cleanup, then to head
                command.upgrade(cfg, "i9e05f78a636")

                eng2 = create_engine(db_url)
                insp = inspect(eng2)
                user_cols = {c["name"] for c in insp.get_columns("users")}
                self.assertNotIn("avatar_url", user_cols)

                search_idx_names = {idx["name"] for idx in insp.get_indexes("searches")}
                self.assertIn("idx_searches_user_pinned_created", search_idx_names)

                saved_idx_names = {idx["name"] for idx in insp.get_indexes("saved_papers")}
                self.assertIn("idx_saved_papers_user_saved_at", saved_idx_names)

                saved_col_map = {c["name"]: c for c in insp.get_columns("saved_papers")}
                self.assertFalse(saved_col_map["user_id"]["nullable"])

                with eng2.connect() as conn:
                    remaining_summaries = conn.execute(text("SELECT tldr FROM summaries")).fetchall()
                    self.assertEqual([r[0] for r in remaining_summaries], ["Good TLDR"])
                eng2.dispose()

                # Upgrade to latest head (adds role, auth_provider, nullable password, restores avatar_url, CHECK constraints & indexes)
                command.upgrade(cfg, "head")
                eng3 = create_engine(db_url)
                try:
                    insp3 = inspect(eng3)
                    head_user_cols = {c["name"]: c for c in insp3.get_columns("users")}
                    self.assertIn("role", head_user_cols)
                    self.assertIn("auth_provider", head_user_cols)
                    self.assertIn("avatar_url", head_user_cols)
                    self.assertTrue(head_user_cols["hashed_password"]["nullable"])

                    head_user_cks = {ck["name"] for ck in insp3.get_check_constraints("users")}
                    self.assertIn("ck_users_role_valid", head_user_cks)
                    self.assertIn("ck_users_auth_provider_valid", head_user_cks)
                    self.assertIn("ck_users_local_requires_password", head_user_cks)

                    with eng3.connect() as conn:
                        idx_row = conn.execute(
                            text(
                                "SELECT 1 FROM sqlite_master "
                                "WHERE type = 'index' AND name = 'uq_users_lower_email'"
                            )
                        ).first()
                        self.assertIsNotNone(idx_row)

                    head_search_idxs = {idx["name"] for idx in insp3.get_indexes("searches")}
                    self.assertIn("ix_searches_pdf_filename", head_search_idxs)
                finally:
                    eng3.dispose()

                # Step 3: Verify clean downgrade to h8d94e67f525 and down to base -> re-upgrade to head
                command.downgrade(cfg, "h8d94e67f525")
                command.downgrade(cfg, "base")
                command.upgrade(cfg, "head")

    def test_delete_search_cleans_up_orphaned_papers_summaries_and_preserves_shared_references(self):
        user_a = User(email="del_owner@example.com", hashed_password="h")
        user_b = User(email="del_other@example.com", hashed_password="h")
        self.db.add_all([user_a, user_b])
        self.db.flush()

        p_orphan = {
            "title": "Orphan Paper",
            "url": "https://arxiv.org/pdf/2501.10001v1",
            "authors": ["A"],
            "summary": {
                "tldr": "Orphan abstract",
                "key_contributions": ["C1"],
                "methods": ["M1"],
                "results": ["R1"],
                "why_it_matters": "Important",
                "citation": "A, 2025",
            },
        }
        p_saved = {
            "title": "Bookmarked Paper",
            "url": "https://arxiv.org/pdf/2501.10002v1",
            "authors": ["B"],
            "summary": {
                "tldr": "Saved abstract",
                "key_contributions": ["C2"],
                "methods": ["M2"],
                "results": ["R2"],
                "why_it_matters": "Important",
                "citation": "B, 2025",
            },
        }
        p_shared = {
            "title": "Shared Search Paper",
            "url": "https://arxiv.org/pdf/2501.10003v1",
            "authors": ["C"],
            "summary": {
                "tldr": "Shared abstract",
                "key_contributions": ["C3"],
                "methods": ["M3"],
                "results": ["R3"],
                "why_it_matters": "Important",
                "citation": "C, 2025",
            },
        }

        s1 = PersistenceService.record_search(
            db=self.db,
            query="search one",
            max_results=3,
            enriched_papers=[p_orphan, p_saved, p_shared],
            pdf_filename="report_one.pdf",
            user_id=user_a.id,
        )
        # Also save a full_pdf deep-dive summary on p_orphan
        orphan_row = PersistenceService.find_paper(self.db, url=p_orphan["url"])
        PersistenceService.save_summary(
            db=self.db,
            paper_id=orphan_row.id,
            summary_data={
                "tldr": "Orphan full PDF",
                "key_contributions": ["Full C1"],
                "methods": ["Full M1"],
                "results": ["Full R1"],
                "why_it_matters": "Full impact",
                "citation": "A, 2025",
            },
            prompt_version="v2.0-full",
        )
        # Bookmark p_saved for user_a and include p_shared in user_b's search
        PersistenceService.toggle_saved_paper(db=self.db, user_id=user_a.id, paper_dict=p_saved)
        PersistenceService.record_search(
            db=self.db,
            query="search two",
            max_results=1,
            enriched_papers=[p_shared],
            pdf_filename="report_two.pdf",
            user_id=user_b.id,
        )
        self.db.commit()

        cleanup = PersistenceService.delete_search_and_collect_cleanup(
            db=self.db,
            search_id=s1.id,
            user_id=user_a.id,
        )
        self.assertIsNotNone(cleanup)
        self.assertEqual(cleanup["orphaned_pdf"], "report_one.pdf")
        self.assertEqual(len(cleanup["deleted_papers"]), 1)
        self.assertEqual(cleanup["deleted_papers"][0]["arxiv_id"], "2501.10001")

        # Orphaned paper + ALL its summaries (abstract + full_pdf) must be gone
        self.assertIsNone(PersistenceService.find_paper(self.db, url=p_orphan["url"]))
        remaining_summaries_for_orphan = self.db.scalars(
            select(Summary).where(Summary.paper_id == orphan_row.id)
        ).all()
        self.assertEqual(remaining_summaries_for_orphan, [])

        # Saved and shared papers + summaries remain untouched
        saved_row = PersistenceService.find_paper(self.db, url=p_saved["url"])
        shared_row = PersistenceService.find_paper(self.db, url=p_shared["url"])
        self.assertIsNotNone(saved_row)
        self.assertIsNotNone(shared_row)
        self.assertEqual(len(self.db.scalars(select(SavedPaper)).all()), 1)
        self.assertEqual(len(self.db.scalars(select(Search)).all()), 1)

    def test_user_auth_check_constraints_enforced(self):
        # 1. Invalid role rejected
        bad_role = User(email="bad_role@example.com", hashed_password="h", role="superadmin")
        self.db.add(bad_role)
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

        # 2. Invalid auth_provider rejected
        bad_provider = User(email="bad_prov@example.com", hashed_password="h", auth_provider="github")
        self.db.add(bad_provider)
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

        # 3. Local account without password rejected
        bad_local = User(email="local_nopw@example.com", hashed_password=None, auth_provider="local")
        self.db.add(bad_local)
        with self.assertRaises(IntegrityError):
            self.db.commit()
        self.db.rollback()

        # 4. Google user without password AND Google user with password both accepted
        g1 = User(email="google_nopw@example.com", hashed_password=None, auth_provider="google", role="user")
        g2 = User(email="google_withpw@example.com", hashed_password="h", auth_provider="google", role="admin")
        self.db.add_all([g1, g2])
        self.db.commit()
        self.assertIsNotNone(g1.id)
        self.assertIsNotNone(g2.id)

    def test_persistence_bounds_and_toggle_fallback_guard(self):
        owner = User(email="bounds_owner@example.com", hashed_password="h")
        self.db.add(owner)
        self.db.commit()

        long_title = "T" * 600
        long_category = "cs.AI/" + ("X" * 100)
        long_query = "q" * 600
        paper_url = "https://arxiv.org/pdf/2605.12345v1"

        search = PersistenceService.record_search(
            db=self.db,
            query=long_query,
            max_results=1,
            enriched_papers=[{
                "title": long_title,
                "url": paper_url,
                "authors": ["Tester"],
                "category": long_category,
                "summary": {
                    "tldr": "Real summary",
                    "key_contributions": ["Real K1"],
                    "methods": ["Real M1"],
                    "results": ["Real R1"],
                    "why_it_matters": "Real impact",
                    "citation": "Tester, 2026",
                },
            }],
            pdf_filename="shared_report.pdf",
            user_id=owner.id,
        )
        self.assertEqual(len(search.query), 512)
        paper_row = PersistenceService.find_paper(self.db, url=paper_url)
        self.assertEqual(len(paper_row.title), 512)
        self.assertEqual(len(paper_row.category), 64)

        # Bookmarking with a degraded fallback stub must NOT overwrite valid cached summary
        degraded_toggle = PersistenceService.toggle_saved_paper(
            db=self.db,
            user_id=owner.id,
            paper_dict={
                "title": paper_row.title,
                "url": paper_url,
                "authors": ["Tester"],
                "summary": {
                    "tldr": "Fallback stub",
                    "key_contributions": [],
                    "methods": [],
                    "results": [],
                    "why_it_matters": "See paper.",
                    "citation": "Tester, 2026",
                },
            },
        )
        self.assertTrue(degraded_toggle["is_saved"])
        cached = PersistenceService.get_cached_summary(self.db, paper_id=paper_row.id)
        self.assertIsNotNone(cached)
        self.assertEqual(cached.key_contributions, ["Real K1"])

        # Batch PDF reference lookup
        refs = PersistenceService.get_referenced_pdfs(
            self.db, ["shared_report.pdf", "unreferenced.pdf", None]
        )
        self.assertEqual(refs, {"shared_report.pdf"})


if __name__ == "__main__":
    unittest.main()
