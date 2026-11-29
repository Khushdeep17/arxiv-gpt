"""
Tests for backend/app/services/storage_service.py

Verifies the additive S3 storage layer:
  - Configuration detection (is_s3_configured)
  - Upload + presigned URL generation with mocked boto3
  - Graceful fallback on NoCredentialsError / ClientError
  - download_pdf route behaviour with S3 active, inactive, and file-missing
"""

import os
import unittest
from unittest.mock import patch, MagicMock

os.environ.setdefault("GROQ_API_KEY", "mock_groq_key_for_testing")
os.environ.setdefault("JWT_SECRET_KEY", "mock_test_jwt_secret_key_for_storage_suite_32b!")


class TestStorageServiceConfiguration(unittest.TestCase):
    """is_s3_configured reflects the S3_BUCKET_NAME setting."""

    @patch("app.services.storage_service._BUCKET", None)
    def test_not_configured_when_bucket_unset(self):
        from app.services.storage_service import is_s3_configured
        self.assertFalse(is_s3_configured())

    @patch("app.services.storage_service._BUCKET", "my-test-bucket")
    def test_configured_when_bucket_set(self):
        from app.services.storage_service import is_s3_configured
        self.assertTrue(is_s3_configured())


class TestStorageServiceUpload(unittest.TestCase):
    """upload_pdf uploads to S3 and returns an s3:// URI, or None on failure."""

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_upload_pdf_success(self, mock_client_fn):
        mock_s3 = MagicMock()
        mock_client_fn.return_value = mock_s3

        from app.services.storage_service import upload_pdf
        from pathlib import Path

        result = upload_pdf("data/report.pdf")

        self.assertEqual(result, "s3://test-bucket/pdfs/report.pdf")
        mock_s3.upload_file.assert_called_once_with(
            str(Path("data/report.pdf")), "test-bucket", "pdfs/report.pdf"
        )

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_upload_pdf_custom_key(self, mock_client_fn):
        mock_s3 = MagicMock()
        mock_client_fn.return_value = mock_s3

        from app.services.storage_service import upload_pdf
        from pathlib import Path

        result = upload_pdf("data/report.pdf", s3_key="custom/path.pdf")

        self.assertEqual(result, "s3://test-bucket/custom/path.pdf")
        mock_s3.upload_file.assert_called_once_with(
            str(Path("data/report.pdf")), "test-bucket", "custom/path.pdf"
        )

    @patch("app.services.storage_service._BUCKET", None)
    def test_upload_pdf_skipped_when_not_configured(self):
        from app.services.storage_service import upload_pdf

        result = upload_pdf("data/report.pdf")
        self.assertIsNone(result)

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_upload_pdf_returns_none_on_no_credentials(self, mock_client_fn):
        from botocore.exceptions import NoCredentialsError
        from app.services.storage_service import upload_pdf

        mock_s3 = MagicMock()
        mock_s3.upload_file.side_effect = NoCredentialsError()
        mock_client_fn.return_value = mock_s3

        result = upload_pdf("data/report.pdf")
        self.assertIsNone(result)

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_upload_pdf_returns_none_on_client_error(self, mock_client_fn):
        from botocore.exceptions import ClientError
        from app.services.storage_service import upload_pdf

        mock_s3 = MagicMock()
        mock_s3.upload_file.side_effect = ClientError(
            {"Error": {"Code": "AccessDenied", "Message": "Forbidden"}},
            "PutObject",
        )
        mock_client_fn.return_value = mock_s3

        result = upload_pdf("data/report.pdf")
        self.assertIsNone(result)


class TestStorageServicePresignedUrl(unittest.TestCase):
    """get_presigned_url generates HTTPS URLs or returns None on failure."""

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_presigned_url_success(self, mock_client_fn):
        mock_s3 = MagicMock()
        mock_s3.generate_presigned_url.return_value = "https://s3.amazonaws.com/signed"
        mock_client_fn.return_value = mock_s3

        from app.services.storage_service import get_presigned_url

        url = get_presigned_url("pdfs/report.pdf")
        self.assertEqual(url, "https://s3.amazonaws.com/signed")
        mock_s3.generate_presigned_url.assert_called_once()

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_presigned_url_sanitizes_disposition_filename(self, mock_client_fn):
        mock_s3 = MagicMock()
        mock_s3.generate_presigned_url.return_value = "https://s3.amazonaws.com/signed"
        mock_client_fn.return_value = mock_s3

        from app.services.storage_service import get_presigned_url

        get_presigned_url('pdfs/bad"name;test.pdf', check_exists=False)
        params = mock_s3.generate_presigned_url.call_args.kwargs["Params"]
        self.assertEqual(params["ResponseContentDisposition"], 'attachment; filename="bad_name_test.pdf"')

    @patch("app.services.storage_service._BUCKET", None)
    def test_presigned_url_returns_none_when_not_configured(self):
        from app.services.storage_service import get_presigned_url

        self.assertIsNone(get_presigned_url("pdfs/report.pdf"))

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_presigned_url_returns_none_on_error(self, mock_client_fn):
        from botocore.exceptions import ClientError
        from app.services.storage_service import get_presigned_url

        mock_s3 = MagicMock()
        mock_s3.generate_presigned_url.side_effect = ClientError(
            {"Error": {"Code": "NoSuchKey", "Message": "Not found"}},
            "GetObject",
        )
        mock_client_fn.return_value = mock_s3

        self.assertIsNone(get_presigned_url("pdfs/nonexistent.pdf"))

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_presigned_url_returns_none_when_head_object_missing(self, mock_client_fn):
        from botocore.exceptions import ClientError
        from app.services.storage_service import get_presigned_url

        mock_s3 = MagicMock()
        mock_s3.head_object.side_effect = ClientError(
            {"Error": {"Code": "404", "Message": "Not Found"}},
            "HeadObject",
        )
        mock_client_fn.return_value = mock_s3

        self.assertIsNone(get_presigned_url("pdfs/missing.pdf"))
        mock_s3.generate_presigned_url.assert_not_called()


class TestStorageServiceConvenience(unittest.TestCase):
    """upload_and_get_presigned_url combines upload + presign."""

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_upload_and_get_presigned_url_success(self, mock_client_fn):
        mock_s3 = MagicMock()
        mock_s3.generate_presigned_url.return_value = "https://presigned.url"
        mock_client_fn.return_value = mock_s3

        from app.services.storage_service import upload_and_get_presigned_url

        result = upload_and_get_presigned_url("data/report.pdf")

        self.assertEqual(result["s3_uri"], "s3://test-bucket/pdfs/report.pdf")
        self.assertEqual(result["presigned_url"], "https://presigned.url")

    @patch("app.services.storage_service._BUCKET", None)
    def test_upload_and_get_presigned_url_not_configured(self):
        from app.services.storage_service import upload_and_get_presigned_url

        result = upload_and_get_presigned_url("data/report.pdf")
        self.assertIsNone(result["s3_uri"])
        self.assertIsNone(result["presigned_url"])


class TestDownloadPdfRouteWithS3(unittest.TestCase):
    """download_pdf route: S3 redirect, local fallback, and 404."""

    @classmethod
    def setUpClass(cls):
        from app.main import app as fastapi_app
        from starlette.testclient import TestClient
        cls.client = TestClient(fastapi_app)

    @patch("app.services.storage_service.get_presigned_url", return_value="https://s3.presigned/report.pdf")
    @patch("app.services.storage_service.is_s3_configured", return_value=True)
    def test_s3_active_redirects_307(self, mock_configured, mock_presign):
        response = self.client.get(
            "/download_pdf",
            params={"filename": "report.pdf"},
            follow_redirects=False,
        )
        self.assertEqual(response.status_code, 307)
        self.assertIn("s3.presigned", response.headers["location"])
        mock_presign.assert_called_once_with("pdfs/report.pdf")

    @patch("app.services.storage_service.get_presigned_url", return_value=None)
    @patch("app.services.storage_service.is_s3_configured", return_value=True)
    def test_s3_active_but_missing_object_falls_back_to_local(self, mock_configured, mock_presign):
        # S3 key doesn't exist → presigned returns None → local disk lookup
        os.makedirs("data", exist_ok=True)
        test_path = os.path.join("data", "s3_fallback_test.pdf")
        with open(test_path, "wb") as f:
            f.write(b"%PDF-1.4 fallback content")
        try:
            response = self.client.get(
                "/download_pdf",
                params={"filename": "s3_fallback_test.pdf"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content.startswith(b"%PDF-1.4"))
        finally:
            os.remove(test_path)
            try:
                os.rmdir("data")
            except OSError:
                pass

    @patch("app.services.storage_service.is_s3_configured", return_value=False)
    def test_s3_inactive_serves_local_file(self, mock_configured):
        os.makedirs("data", exist_ok=True)
        test_path = os.path.join("data", "local_only_test.pdf")
        with open(test_path, "wb") as f:
            f.write(b"%PDF-1.4 local only")
        try:
            response = self.client.get(
                "/download_pdf",
                params={"filename": "local_only_test.pdf"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.content.startswith(b"%PDF-1.4"))
        finally:
            os.remove(test_path)
            try:
                os.rmdir("data")
            except OSError:
                pass

    @patch("app.services.storage_service.get_presigned_url", return_value=None)
    @patch("app.services.storage_service.is_s3_configured", return_value=True)
    def test_missing_everywhere_returns_404(self, mock_configured, mock_presign):
        response = self.client.get(
            "/download_pdf",
            params={"filename": "absolutely_nonexistent.pdf"},
        )
        self.assertEqual(response.status_code, 404)
        self.assertIn("PDF not found", response.text)

    @patch("app.services.storage_service.get_presigned_url", return_value="https://s3.presigned/report.pdf")
    @patch("app.services.storage_service.is_s3_configured", return_value=True)
    def test_s3_active_resolve_returns_json_url(self, mock_configured, mock_presign):
        response = self.client.get(
            "/download_pdf",
            params={"filename": "report.pdf", "resolve": "true"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "storage": "s3",
                "download_url": "https://s3.presigned/report.pdf",
                "filename": "report.pdf",
            },
        )

    @patch("app.services.storage_service.is_s3_configured", return_value=False)
    def test_s3_inactive_resolve_returns_local_metadata(self, mock_configured):
        os.makedirs("data", exist_ok=True)
        test_path = os.path.join("data", "resolve_local_test.pdf")
        with open(test_path, "wb") as f:
            f.write(b"%PDF-1.4 local resolve")
        try:
            response = self.client.get(
                "/download_pdf",
                params={"filename": "resolve_local_test.pdf", "resolve": "true"},
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json(),
                {
                    "storage": "local",
                    "download_url": None,
                    "filename": "resolve_local_test.pdf",
                },
            )
        finally:
            os.remove(test_path)
            try:
                os.rmdir("data")
            except OSError:
                pass

    @patch("app.services.storage_service.is_s3_configured", return_value=False)
    def test_invalid_empty_or_dot_filename_returns_400(self, mock_configured):
        for bad in ("", ".", "..", "///", "arxiv_gpt.db", "notes.txt", "nested/report.pdf"):
            response = self.client.get("/download_pdf", params={"filename": bad})
            self.assertEqual(response.status_code, 400)

    @patch("app.services.storage_service._BUCKET", "test-bucket")
    @patch("app.services.storage_service._client")
    def test_delete_pdf_calls_s3_delete_object(self, mock_client_fn):
        mock_s3 = MagicMock()
        mock_client_fn.return_value = mock_s3

        from app.services.storage_service import delete_pdf

        self.assertTrue(delete_pdf("pdfs/old_report.pdf"))
        mock_s3.delete_object.assert_called_once_with(
            Bucket="test-bucket", Key="pdfs/old_report.pdf"
        )

    @patch("app.services.storage_service._BUCKET", None)
    def test_delete_pdf_returns_false_when_not_configured(self):
        from app.services.storage_service import delete_pdf

        self.assertFalse(delete_pdf("pdfs/old_report.pdf"))

    def test_delete_local_pdf_removes_file(self):
        from app.services.storage_service import delete_local_pdf

        os.makedirs("data", exist_ok=True)
        fname = "delete_local_test.pdf"
        fpath = os.path.join("data", fname)
        with open(fpath, "wb") as f:
            f.write(b"%PDF-1.4 delete")
        try:
            self.assertTrue(delete_local_pdf(fname))
            self.assertFalse(os.path.exists(fpath))
        finally:
            if os.path.exists(fpath):
                os.remove(fpath)
            try:
                os.rmdir("data")
            except OSError:
                pass


if __name__ == "__main__":
    unittest.main()
