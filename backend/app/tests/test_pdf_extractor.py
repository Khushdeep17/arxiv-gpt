import asyncio
import io
import os
import unittest
from unittest.mock import patch

from reportlab.pdfgen import canvas
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")

from app.core.config import settings
from app.db.base import Base
from app.models.schemas import SearchRequest
from app.services.job_service import compute_query_hash
from app.services.pdf_extractor_service import (
    _normalize_arxiv_pdf_url,
    extract_text_from_pdf_bytes,
    fetch_and_extract_pdf_text,
    slice_balanced_text,
)
from app.services.persistence_service import PersistenceService
from app.services.summarizer_service import (
    ABSTRACT_SYSTEM_PROMPT,
    FULL_PAPER_SYSTEM_PROMPT,
    SummarizerService,
    UpstreamRateLimitError,
    _build_messages,
    extract_json,
)
from app.tests.db_test_utils import create_test_engine, safe_clean_test_tables, safe_teardown_test_db


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _make_sample_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)

    # Page 1: Title, Abstract & Introduction
    c.drawString(50, 760, "Efficient Sparse Mixture of Experts for Long-Context Reasoning")
    c.drawString(50, 730, "Abstract: We introduce TopK-Router, reducing inference FLOPs by 42% on GSM8K.")
    c.drawString(50, 700, "1. Introduction: Scaling dense transformers incurs high memory bandwidth overhead " * 4)
    c.showPage()

    # Page 2: Methodology & Experiments
    c.drawString(50, 760, "2. Methods: Auxiliary-free load balancing across 16 experts with token capacity 1.25.")
    c.drawString(50, 730, "3. Experiments: On MMLU, our 3.8B active model achieves 78.4% accuracy vs 74.1% baseline. " * 4)
    c.showPage()

    # Page 3: Conclusion + References (References block should be trimmed)
    c.drawString(50, 760, "4. Conclusion: Sparse routing preserves reasoning quality at 2.1x higher throughput.")
    c.drawString(50, 720, "References")
    c.drawString(50, 700, "[1] Fake Reference Entry Should Not Consume Tokens In Extracted Text.")
    c.showPage()

    c.save()
    return buf.getvalue()


class TestPdfExtractorAndDeepMode(unittest.TestCase):

    def test_normalize_arxiv_pdf_url(self):
        self.assertEqual(
            _normalize_arxiv_pdf_url("https://arxiv.org/abs/2402.01739v2"),
            "https://arxiv.org/pdf/2402.01739v2",
        )
        self.assertEqual(
            _normalize_arxiv_pdf_url("http://arxiv.org/pdf/1706.03762"),
            "https://arxiv.org/pdf/1706.03762",
        )
        self.assertIsNone(_normalize_arxiv_pdf_url("ftp://example.com/file.pdf"))

    def test_extract_text_from_pdf_bytes_extracts_sections_and_strips_references(self):
        pdf_bytes = _make_sample_pdf_bytes()
        extracted = extract_text_from_pdf_bytes(pdf_bytes)

        self.assertIsNotNone(extracted)
        self.assertIn("TopK-Router", extracted)
        self.assertIn("Auxiliary-free load balancing", extracted)
        self.assertIn("78.4% accuracy", extracted)
        self.assertIn("2.1x higher throughput", extracted)
        self.assertNotIn("Fake Reference Entry", extracted)

    def test_fetch_and_extract_pdf_text_handles_invalid_url_gracefully(self):
        result = _run(fetch_and_extract_pdf_text("not-a-valid-url"))
        self.assertIsNone(result)

    def test_summarizer_prompts_and_json_cleanup(self):
        paper_abs = {
            "title": "Test Paper",
            "authors": ["Alice Smith", "Bob Jones"],
            "published": "2026-01-01",
            "summary": "Abstract text with 91.2% accuracy.",
        }
        abs_msgs = _build_messages(paper_abs)
        self.assertEqual(abs_msgs[0]["content"], ABSTRACT_SYSTEM_PROMPT)

        paper_full = {**paper_abs, "full_text": "Methods section and ablation tables..."}
        full_msgs = _build_messages(paper_full)
        self.assertEqual(full_msgs[0]["content"], FULL_PAPER_SYSTEM_PROMPT)
        self.assertIn("Methods section and ablation tables", full_msgs[1]["content"])

        raw_llm = (
            "<think>Internal reasoning here</think>\n"
            "```json\n"
            '{"tldr": "Concise summary", "key_contributions": ["A", "A", "B"], '
            '"methods": ["M1"], "results": ["91.2% acc"], "why_it_matters": "High impact", "citation": "Smith et al., 2026"}\n'
            "```"
        )
        parsed = extract_json(raw_llm)
        self.assertEqual(parsed["tldr"], "Concise summary")
        self.assertEqual(parsed["key_contributions"], ["A", "B"])
        self.assertEqual(parsed["results"], ["91.2% acc"])

    def test_search_request_normalizes_analysis_mode_and_hash_separates_modes(self):
        req_default = SearchRequest(query="mixture of experts")
        req_full = SearchRequest(query="mixture of experts", analysis_mode="deep_read")
        self.assertEqual(req_default.analysis_mode, "abstract")
        self.assertEqual(req_full.analysis_mode, "full")

        hash_abs = compute_query_hash("mixture of experts", 3, analysis_mode="abstract")
        hash_full = compute_query_hash("mixture of experts", 3, analysis_mode="full")
        self.assertNotEqual(hash_abs, hash_full)

    def test_persistence_isolates_abstract_and_full_pdf_summaries_without_db_migration(self):
        engine = create_test_engine()
        Base.metadata.create_all(engine)
        SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = SessionLocal()
        try:
            papers_abs = [{
                "title": "Deep Read Persistence Paper",
                "url": "https://arxiv.org/abs/2602.12345",
                "authors": ["Ada Lovelace"],
                "published": "2026-02-01",
                "category": "cs.AI",
                "summary": {
                    "tldr": "Abstract scan summary",
                    "key_contributions": ["Abs C1"],
                    "methods": ["Abs M1"],
                    "results": ["Abs R1"],
                    "why_it_matters": "Abs Why",
                    "citation": "Lovelace, 2026",
                },
                "abstract": "Original abstract body",
                "analysis_source": "abstract",
            }]
            PersistenceService.record_search(
                db=db,
                query="analytical engine",
                max_results=1,
                enriched_papers=papers_abs,
            )

            papers_full = [{
                **papers_abs[0],
                "summary": {
                    "tldr": "Full PDF deep read summary",
                    "key_contributions": ["PDF C1"],
                    "methods": ["PDF M1"],
                    "results": ["99.1% on Benchmark X"],
                    "why_it_matters": "PDF Why",
                    "citation": "Lovelace, 2026",
                },
                "analysis_source": "full_pdf",
            }]
            PersistenceService.record_search(
                db=db,
                query="analytical engine deep",
                max_results=1,
                enriched_papers=papers_full,
            )

            paper = PersistenceService.find_paper(db, url="https://arxiv.org/abs/2602.12345")
            cached_abs = PersistenceService.get_cached_summary(
                db, paper.id, prompt_version=settings.SUMMARY_PROMPT_VERSION
            )
            cached_full = PersistenceService.get_cached_summary(
                db, paper.id, prompt_version=f"{settings.SUMMARY_PROMPT_VERSION}-full"
            )
            self.assertIsNotNone(cached_abs)
            self.assertIsNotNone(cached_full)
            self.assertEqual(cached_abs.tldr, "Abstract scan summary")
            self.assertEqual(cached_full.tldr, "Full PDF deep read summary")

            recent = PersistenceService.get_recent_searches(db, limit=5, allow_unscoped=True)
            self.assertEqual(recent[0]["papers"][0]["analysis_source"], "full_pdf")
            self.assertEqual(recent[0]["papers"][0]["abstract"], "Original abstract body")
            self.assertEqual(recent[0]["papers"][0]["abstract_summary"]["tldr"], "Abstract scan summary")
            self.assertEqual(recent[0]["papers"][0]["full_summary"]["tldr"], "Full PDF deep read summary")

            import uuid
            from app.models.db_models import User
            user_id = uuid.uuid4()
            db.add(User(id=user_id, email="saved_test@example.com", hashed_password="x", is_active=True))
            db.commit()
            PersistenceService.toggle_saved_paper(
                db=db,
                user_id=user_id,
                paper_dict=papers_full[0],
            )
            saved = PersistenceService.get_user_saved_papers(db, user_id=user_id)
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["analysis_source"], "full_pdf")
            self.assertEqual(saved[0]["summary"]["results"], ["99.1% on Benchmark X"])
            self.assertEqual(saved[0]["abstract_summary"]["tldr"], "Abstract scan summary")
            self.assertEqual(saved[0]["full_summary"]["tldr"], "Full PDF deep read summary")
        finally:
            safe_clean_test_tables(db, engine)
            db.close()
            safe_teardown_test_db(engine)

    def test_deep_dive_endpoint_runs_single_pdf_and_uses_db_cache_on_repeat(self):
        os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_for_deep_dive_32b!")
        from starlette.testclient import TestClient
        from app.db.session import get_db
        from app.main import app as fastapi_app

        engine = create_test_engine()
        Base.metadata.create_all(engine)
        TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

        def override_get_db():
            session = TestSession()
            try:
                yield session
            finally:
                session.close()

        fastapi_app.dependency_overrides[get_db] = override_get_db
        client = TestClient(fastapi_app)
        try:
            mock_summary = {
                "tldr": "Comprehensive full-PDF overview of sparse routing.",
                "key_contributions": ["Contribution Detail: Auxiliary-free balancing."],
                "methods": ["Router Mechanism: Top-K gating across 16 experts."],
                "results": ["MMLU Benchmark: 78.4% accuracy (+4.3% vs baseline)."],
                "why_it_matters": "Reduces inference cost. Limitations & Caveats: Evaluated only on English benchmarks.",
                "citation": "Smith et al., 2026",
            }
            payload = {
                "title": "Sparse MoE Deep Paper",
                "url": "https://arxiv.org/pdf/2603.54321",
                "authors": ["Alice Smith", "Bob Jones"],
                "published": "2026-03-01",
                "category": "cs.CL",
                "abstract": "Short abstract.",
            }

            with patch(
                "app.api.routes.fetch_and_extract_pdf_text",
                return_value="Full PDF body text covering methods and experiments.",
            ) as mock_pdf, patch(
                "app.api.routes.SummarizerService.summarize_deep_dive_async",
                return_value=mock_summary,
            ) as mock_sum, patch(
                "app.api.routes.cache_get",
                return_value=None,
            ), patch(
                "app.api.routes.cache_set",
                return_value=None,
            ):
                res1 = client.post("/api/v1/research/deep-dive", json=payload)
                self.assertEqual(res1.status_code, 200)
                data1 = res1.json()
                self.assertFalse(data1["cached"])
                self.assertEqual(data1["analysis_source"], "full_pdf")
                self.assertEqual(data1["summary"]["results"], ["MMLU Benchmark: 78.4% accuracy (+4.3% vs baseline)."])
                self.assertEqual(mock_pdf.call_count, 1)
                self.assertEqual(mock_sum.call_count, 1)
                self.assertIn("Full PDF body text", mock_sum.call_args[0][0]["full_text"])

                # Repeat call hits Postgres v2.0-full cache with 0 extra PDF/LLM calls
                res2 = client.post("/api/v1/research/deep-dive", json=payload)
                self.assertEqual(res2.status_code, 200)
                data2 = res2.json()
                self.assertTrue(data2["cached"])
                self.assertEqual(mock_pdf.call_count, 1)
                self.assertEqual(mock_sum.call_count, 1)
        finally:
            fastapi_app.dependency_overrides.pop(get_db, None)
            session = TestSession()
            try:
                safe_clean_test_tables(session, engine)
            finally:
                session.close()
            safe_teardown_test_db(engine)

    def test_slice_balanced_text_preserves_opening_methods_and_conclusion(self):
        long_text = (
            "INTRO_MARKER " + ("a" * 15000)
            + " METHOD_MARKER " + ("b" * 15000)
            + " CONCLUSION_MARKER"
        )
        sliced = slice_balanced_text(long_text, max_chars=13500)
        self.assertLessEqual(len(sliced), 13500)
        self.assertIn("INTRO_MARKER", sliced)
        self.assertIn("METHOD_MARKER", sliced)
        self.assertIn("CONCLUSION_MARKER", sliced)

    def test_summarize_deep_dive_shrinks_and_retries_on_413_error(self):
        from types import SimpleNamespace

        class MockMsg:
            content = '{"tldr": "Shrunk deep dive ok", "key_contributions": ["C1"], "methods": ["M1"], "results": ["R1"], "why_it_matters": "W1", "citation": "Smith, 2026"}'

        class MockChoice:
            message = MockMsg()

        calls = []

        async def mock_create(**kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise RuntimeError("Error code: 413 - Request too large: Limit 8000, Requested 9200")
            return SimpleNamespace(choices=[MockChoice()])

        fake_client = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(create=mock_create))
        )
        paper = {
            "title": "Large Math Paper",
            "authors": ["Alice Smith"],
            "published": "2026-01-01",
            "summary": "Short abstract",
            "full_text": "X" * 13500,
        }
        with patch("app.services.summarizer_service._get_async_client", return_value=fake_client):
            result = _run(SummarizerService.summarize_deep_dive_async(paper))

        self.assertEqual(len(calls), 2)
        self.assertLess(len(calls[1]["messages"][1]["content"]), len(calls[0]["messages"][1]["content"]))
        self.assertEqual(result["tldr"], "Shrunk deep dive ok")

    def test_deep_dive_endpoint_returns_429_with_retry_after_on_upstream_limit(self):
        os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_for_deep_dive_32b!")
        from starlette.testclient import TestClient
        from app.db.session import get_db
        from app.main import app as fastapi_app

        engine = create_test_engine()
        Base.metadata.create_all(engine)
        TestSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

        def override_get_db():
            session = TestSession()
            try:
                yield session
            finally:
                session.close()

        fastapi_app.dependency_overrides[get_db] = override_get_db
        client = TestClient(fastapi_app)
        try:
            payload = {
                "title": "Rate Limited Paper",
                "url": "https://arxiv.org/pdf/2603.99999",
                "authors": ["Bob"],
                "published": "2026-03-01",
                "category": "cs.DC",
                "abstract": "Short abstract.",
            }
            with patch(
                "app.api.routes.fetch_and_extract_pdf_text",
                return_value="Full PDF body text...",
            ), patch(
                "app.api.routes.SummarizerService.summarize_deep_dive_async",
                side_effect=UpstreamRateLimitError("Wait 22s", retry_after=22),
            ), patch(
                "app.api.routes.cache_get",
                return_value=None,
            ):
                res = client.post("/api/v1/research/deep-dive", json=payload)
                self.assertEqual(res.status_code, 429)
                self.assertEqual(res.headers.get("retry-after"), "22")
        finally:
            fastapi_app.dependency_overrides.pop(get_db, None)
            session = TestSession()
            try:
                safe_clean_test_tables(session, engine)
            finally:
                session.close()
            safe_teardown_test_db(engine)

    def test_pdf_service_format_rich_text_converts_markdown_bold_safely(self):
        from app.services.pdf_service import PDFService

        formatted_md = PDFService._format_rich_text("**SEA Module:** Handles <unsafe> & checks.")
        self.assertEqual(formatted_md, "<b>SEA Module:</b> Handles &lt;unsafe&gt; &amp; checks.")

        formatted_plain = PDFService._format_rich_text("HotpotQA Performance: 0.453 F1.")
        self.assertEqual(formatted_plain, "<b>HotpotQA Performance:</b> 0.453 F1.")

    def test_ssrf_non_arxiv_urls_and_redirects_blocked(self):
        from unittest.mock import MagicMock

        for bad_url in (
            "http://127.0.0.1:8000/secret.pdf",
            "http://169.254.169.254/latest/meta-data/",
            "https://evil.example/pdf/1706.03762",
            "https://user@arxiv.org/pdf/1706.03762",
        ):
            self.assertIsNone(_normalize_arxiv_pdf_url(bad_url), f"Should reject {bad_url}")

        # Redirects away from arXiv domain must be blocked
        redirect_resp = MagicMock()
        redirect_resp.status_code = 302
        redirect_resp.headers = {"location": "http://169.254.169.254/latest/meta-data/"}

        class _FakeStreamCtx:
            async def __aenter__(self):
                return redirect_resp

            async def __aexit__(self, *args):
                return False

        fake_client = MagicMock()
        fake_client.stream.return_value = _FakeStreamCtx()

        class _FakeClientCtx:
            async def __aenter__(self):
                return fake_client

            async def __aexit__(self, *args):
                return False

        with patch("app.services.pdf_extractor_service.httpx.AsyncClient", return_value=_FakeClientCtx()):
            res = _run(fetch_and_extract_pdf_text("https://arxiv.org/pdf/1706.03762"))
            self.assertIsNone(res)

    def test_pdf_service_sanitizes_and_escapes_link_urls(self):
        from app.services.pdf_service import PDFService
        import tempfile

        self.assertEqual(PDFService._sanitize_pdf_href("javascript:alert(1)"), "#")
        self.assertEqual(
            PDFService._sanitize_pdf_href("https://arxiv.org/abs/1706.03762?a=1&b='x'"),
            "https://arxiv.org/abs/1706.03762?a=1&amp;b=&apos;x&apos;",
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            fname = PDFService.generate(
                papers=[{
                    "title": "URL Escaping Paper",
                    "authors": ["Alice"],
                    "published": "2026-01-01",
                    "category": "cs.AI",
                    "url": "https://arxiv.org/abs/1706.03762?x=1&y='test'",
                    "summary": {"tldr": "Safe link build."},
                }],
                query="xml safety",
                output_dir=tmpdir,
            )
            self.assertIsNotNone(fname)
