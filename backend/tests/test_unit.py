"""Unit tests for pure backend services and utilities (no DB required)."""
import io
import tempfile
from types import SimpleNamespace

import openpyxl
import pytest
from fastapi import HTTPException, UploadFile
from starlette.datastructures import Headers

from app.core.security import create_access_token, decode_token, hash_password, verify_password
from app.services.ai_service import AnomalyDetector
from app.services.excel_service import parse_line_list, parse_pms
from app.services.ocr_service import parse_iso_data
from app.services.rule_engine import _normalize_size
from app.utils.file_utils import (
    ALLOWED_EXCEL_TYPES,
    ALLOWED_IMAGE_TYPES,
    ALLOWED_PDF_TYPES,
    validate_file_type,
)


def _make_xlsx_bytes(headers: list[str], rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestSecurity:
    def test_password_hash_and_verify(self):
        hashed = hash_password("StrongPass1!")
        assert hashed != "StrongPass1!"
        assert verify_password("StrongPass1!", hashed) is True
        assert verify_password("wrong", hashed) is False

    def test_jwt_round_trip(self):
        token = create_access_token({"sub": "user-123", "role": "admin"})
        payload = decode_token(token)
        assert payload["sub"] == "user-123"
        assert payload["role"] == "admin"
        assert "exp" in payload


class TestFileValidation:
    def test_accepts_valid_xlsx_explicit_mime(self):
        data = _make_xlsx_bytes(["Line Number", "Pipe Size", "Spec"], [["L-1", '4"', "A1A"]])
        upload = UploadFile(
            file=io.BytesIO(data),
            filename="lines.xlsx",
            headers=Headers({"content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}),
        )
        validate_file_type(upload, ALLOWED_EXCEL_TYPES)
        assert upload.file.tell() == 0

    def test_accepts_valid_xlsx_octet_stream(self):
        data = _make_xlsx_bytes(["Line Number", "Pipe Size", "Spec"], [["L-1", '4"', "A1A"]])
        upload = UploadFile(
            file=io.BytesIO(data),
            filename="lines.xlsx",
            headers=Headers({"content-type": "application/octet-stream"}),
        )
        validate_file_type(upload, ALLOWED_EXCEL_TYPES)
        assert upload.file.tell() == 0

    def test_rejects_spoofed_octet_stream_magic(self):
        upload = UploadFile(
            file=io.BytesIO(b"not-an-excel-file"),
            filename="lines.xlsx",
            headers=Headers({"content-type": "application/octet-stream"}),
        )
        with pytest.raises(HTTPException) as exc:
            validate_file_type(upload, ALLOWED_EXCEL_TYPES)
        assert exc.value.status_code == 415

    def test_rejects_disallowed_extension_with_octet_stream(self):
        data = _make_xlsx_bytes(["Line Number", "Pipe Size", "Spec"], [["L-1", '4"', "A1A"]])
        upload = UploadFile(
            file=io.BytesIO(data),
            filename="payload.exe",
            headers=Headers({"content-type": "application/octet-stream"}),
        )
        with pytest.raises(HTTPException) as exc:
            validate_file_type(upload, ALLOWED_EXCEL_TYPES)
        assert exc.value.status_code == 415

    def test_rejects_extension_mime_mismatch(self):
        upload = UploadFile(
            file=io.BytesIO(b"%PDF-1.4\n"),
            filename="drawing.png",
            headers=Headers({"content-type": "application/pdf"}),
        )
        with pytest.raises(HTTPException) as exc:
            validate_file_type(upload, ALLOWED_PDF_TYPES | ALLOWED_IMAGE_TYPES)
        assert exc.value.status_code == 415


class TestExcelService:
    def test_parse_line_list_valid(self):
        data = _make_xlsx_bytes(
            ["Line No", "Size", "Piping Class", "From", "To", "Service"],
            [["L-100", '6"', "A1B", "Pump-1", "HX-1", "Water"], [None, None, None, None, None, None]],
        )
        with tempfile.NamedTemporaryFile(suffix=".xlsx") as f:
            f.write(data)
            f.flush()
            rows = parse_line_list(f.name)
        assert len(rows) == 1
        assert rows[0]["line_number"] == "L-100"
        assert rows[0]["pipe_size"] == '6"'
        assert rows[0]["spec"] == "A1B"

    def test_parse_line_list_missing_required_columns(self):
        data = _make_xlsx_bytes(["Foo", "Bar"], [["1", "2"]])
        with tempfile.NamedTemporaryFile(suffix=".xlsx") as f:
            f.write(data)
            f.flush()
            with pytest.raises(ValueError, match="Required column"):
                parse_line_list(f.name)

    def test_parse_pms_valid(self):
        data = _make_xlsx_bytes(
            ["Spec Code", "Material", "Rating", "Size Range", "End Connection"],
            [["A1B", "Carbon Steel", "150#", '1"-12"', "BW"]],
        )
        with tempfile.NamedTemporaryFile(suffix=".xlsx") as f:
            f.write(data)
            f.flush()
            rows = parse_pms(f.name)
        assert len(rows) == 1
        assert rows[0]["spec_code"] == "A1B"
        assert rows[0]["material"] == "Carbon Steel"


class TestOCRAndHelpers:
    def test_parse_iso_data(self):
        text = 'LINE NO: 2"-PW-1001-A1A\nSIZE: 2"\nSPEC: A1A\nWELD COUNT: 12\n'
        parsed = parse_iso_data(text)
        assert parsed["line_number"] == '2"-PW-1001-A1A'
        assert parsed["pipe_size"] == '2"'
        assert parsed["spec"] == "A1A"
        assert parsed["weld_count"] == 12

    def test_normalize_size(self):
        assert _normalize_size(' 4" ') == "4"
        assert _normalize_size("DN 100") == "dn100"


class TestAnomalyDetector:
    def test_peer_weld_outlier_and_recommendation(self):
        detector = AnomalyDetector()
        isos = [
            SimpleNamespace(id="1", file_name="a.pdf", line_number="L-1", spec="A1A", pipe_size='4"', weld_count=5),
            SimpleNamespace(id="2", file_name="b.pdf", line_number="L-2", spec="A1A", pipe_size='4"', weld_count=5),
            SimpleNamespace(id="3", file_name="c.pdf", line_number="L-3", spec="A1A", pipe_size='4"', weld_count=40),
        ]
        ll = [
            SimpleNamespace(line_number="L-1", spec="A1A"),
            SimpleNamespace(line_number="L-2", spec="A1A"),
            SimpleNamespace(line_number="L-3", spec="A1A"),
        ]
        pms = [SimpleNamespace(spec_code="A1A")]
        report = detector.analyze_all(isos, ll, pms)
        assert report["total_isos_analysed"] == 3
        outlier = next(r for r in report["results"] if r["iso_id"] == "3")
        assert any(a["type"] == "weld_count_anomaly" and a["severity"] == "high" for a in outlier["anomalies"])
        assert outlier["risk_score"] == 30.0
        assert "Moderate risk" in outlier["recommendation"]

    def test_missing_fields_and_pms_gap(self):
        detector = AnomalyDetector()
        iso = SimpleNamespace(id="1", file_name="x.pdf", line_number="L-9", spec="Z9Z", pipe_size="", weld_count=4)
        res = detector.analyze_iso(iso, [], [])
        types = {a["type"] for a in res["anomalies"]}
        assert "missing_critical_fields" in types
        assert "pms_coverage_gap" in types
        assert res["risk_score"] == 45.0


class TestPhase2Helpers:
    def test_parse_pipe_size_inches(self):
        from app.services.rule_engine import parse_pipe_size_inches

        assert parse_pipe_size_inches('4"') == 4.0
        assert parse_pipe_size_inches("DN100") == 4.0
        assert parse_pipe_size_inches('1/2"') == 0.5
        assert parse_pipe_size_inches('1-1/2"') == 1.5
        assert parse_pipe_size_inches("invalid") is None

    def test_is_size_in_range(self):
        from app.services.rule_engine import is_size_in_range

        assert is_size_in_range('4"', '1"-12"') is True
        assert is_size_in_range('16"', '1"-12"') is False
        assert is_size_in_range("DN50", '1"-6"') is True
        assert is_size_in_range('1-1/2"', '1"-4"') is True
        assert is_size_in_range('6"', '2", 4", 6"') is True
        assert is_size_in_range('8"', '2", 4", 6"') is False
        assert is_size_in_range('4"', ">=2\"") is True
        assert is_size_in_range('1"', ">=2\"") is False
        assert is_size_in_range('4"', "") is None

    def test_sanitize_filename(self):
        from app.utils.file_utils import sanitize_filename

        assert sanitize_filename("../../etc/passwd.pdf") == "passwd.pdf"
        assert ".." not in sanitize_filename("bad/path/my:file.xlsx")
        assert len(sanitize_filename("a" * 300 + ".pdf")) <= 200


class TestPhase3Security:
    def test_rate_limiter_blocks_after_max_attempts(self):
        from app.core.rate_limit import SlidingWindowRateLimiter

        limiter = SlidingWindowRateLimiter(max_attempts=2, window_seconds=60)
        assert limiter.allow("ip:alice")[0] is True
        assert limiter.allow("ip:alice")[0] is True
        allowed, retry_after = limiter.allow("ip:alice")
        assert allowed is False
        assert retry_after >= 1
        assert limiter.allow("ip:bob")[0] is True
        limiter.reset("ip:alice")
        assert limiter.allow("ip:alice")[0] is True

    def test_refresh_token_generation_and_hashing(self):
        from app.core.security import generate_refresh_token, hash_token

        t1 = generate_refresh_token()
        t2 = generate_refresh_token()
        assert t1 != t2
        assert len(hash_token(t1)) == 64
        assert hash_token(t1) == hash_token(t1)
        assert hash_token(t1) != t1


class TestPhase4OCRAndQR:
    def test_parse_iso_data_extended_fields(self):
        text = (
            'LINE NO: 1-1/2"-PW-2001-A1B\n'
            'SIZE: 1-1/2"\n'
            'PIPING CLASS: a1b\n'
            'REV: B\n'
            'SCH 40\n'
            'DESIGN PRESS: 150 PSIG\n'
            'DESIGN TEMP: 120 C\n'
            'FROM: Pump-101\n'
            'TO: HX-202\n'
            'TOTAL WELDS: 9\n'
        )
        parsed = parse_iso_data(text)
        assert parsed["line_number"] == '1-1/2"-PW-2001-A1B'
        assert parsed["pipe_size"] == '1-1/2"'
        assert parsed["spec"] == "A1B"
        assert parsed["revision"] == "B"
        assert parsed["schedule"] == "SCH 40"
        assert parsed["design_pressure"] == "150 PSIG"
        assert parsed["design_temperature"] == "120 C"
        assert parsed["from_equipment"] == "Pump-101"
        assert parsed["to_equipment"] == "HX-202"
        assert parsed["weld_count"] == 9

    def test_compute_field_confidence(self):
        from app.services.ocr_service import compute_field_confidence

        fields = {"line_number": "L-100", "spec": "A1B", "revision": None}
        confs = [("L-100", 92.0), ("A1B", 84.0)]
        scores = compute_field_confidence(fields, confs)
        assert scores["line_number"] == 92.0
        assert scores["spec"] == 84.0
        assert scores["revision"] == 0.0
        assert scores["overall"] == 88.0

    def test_preprocess_image_and_title_block_crop(self):
        from PIL import Image
        from app.services.ocr_service import preprocess_image

        img = Image.new("RGB", (200, 100), color="white")
        full = preprocess_image(img)
        assert full.mode == "L"
        assert full.size == (200, 100)
        cropped = preprocess_image(img, crop_title_block=True)
        assert cropped.mode == "L"
        assert cropped.size == (100, 35)

    def test_ocr_parser_factory(self):
        from app.services.ocr_parsers import TesseractOCRParser, VisionLLMOCRParser, get_ocr_parser

        assert isinstance(get_ocr_parser("tesseract"), TesseractOCRParser)
        vision = get_ocr_parser("vision")
        assert isinstance(vision, VisionLLMOCRParser)
        with pytest.raises(RuntimeError, match="VISION_OCR_API_KEY"):
            vision.extract("/tmp/dummy.png")
        with pytest.raises(ValueError, match="Unsupported OCR provider"):
            get_ocr_parser("unknown_engine")

    def test_generate_qr_svg(self):
        from app.services.qr_service import generate_qr_svg

        svg = generate_qr_svg("piping-qc://iso/test-id")
        assert b"<svg" in svg
        assert b"</svg>" in svg


class TestBatchBServices:
    def test_generate_qc_report_pdf(self):
        from app.services.pdf_service import generate_qc_report_pdf

        pdf_bytes = generate_qc_report_pdf(
            summary={
                "total_isos": 1,
                "total_validations": 2,
                "pass_count": 1,
                "warning_count": 0,
                "total_errors": 1,
                "pass_rate": 50.0,
            },
            isos=[
                {
                    "file_name": "iso_1.pdf",
                    "project_name": "Plant-A",
                    "line_number": "L-100",
                    "pipe_size": '4"',
                    "spec": "A1B",
                    "revision": "0",
                    "status": "processed",
                }
            ],
            validations=[
                {
                    "line_number": "L-100",
                    "spec": "A1B",
                    "rule_name": "spec_match",
                    "result": "pass",
                    "message": "Spec matches.",
                },
                {
                    "line_number": "L-100",
                    "spec": "A1B",
                    "rule_name": "size_match",
                    "result": "fail",
                    "message": "Size mismatch.",
                },
            ],
            project_name="Plant-A",
        )
        assert pdf_bytes.startswith(b"%PDF")
        assert len(pdf_bytes) > 500

    def test_parse_bom_entries_csv_and_missing_col(self):
        from app.services.excel_service import parse_bom_entries

        csv_data = "Item #,Component,Size,Spec,Material,Qty\n1,Pipe,4\",a1b,Carbon Steel,3\n2,Elbow,4\",a1b,Carbon Steel,2\n"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv") as f:
            f.write(csv_data)
            f.flush()
            rows = parse_bom_entries(f.name)
        assert len(rows) == 2
        assert rows[0]["component_type"] == "Pipe"
        assert rows[0]["spec"] == "A1B"
        assert rows[0]["quantity"] == 3

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv") as f:
            f.write("Foo,Bar\n1,2\n")
            f.flush()
            with pytest.raises(ValueError, match="component_type"):
                parse_bom_entries(f.name)

    def test_metrics_registry_renders_prometheus(self):
        from app.core.metrics import MetricsRegistry

        reg = MetricsRegistry()
        reg.record_http("GET", "/health", 200, 0.012)
        reg.record_ocr_job("processed")
        out = reg.render_prometheus()
        assert 'http_requests_total{method="GET",path="/health",status="200"} 1' in out
        assert 'ocr_jobs_total{status="processed"} 1' in out

    def test_local_storage_backend_round_trip_and_traversal_guard(self):
        from app.services.storage import LocalStorageBackend, get_storage_backend

        with tempfile.TemporaryDirectory() as tmp:
            store = LocalStorageBackend(base_dir=tmp)
            saved = store.save_bytes("iso/test.txt", b"hello-qc")
            assert "test.txt" in saved
            assert store.read_bytes("iso/test.txt") == b"hello-qc"
            store.delete("iso/test.txt")
            with pytest.raises(ValueError, match="Unsafe storage key"):
                store.save_bytes("../../escape.txt", b"bad")

        assert isinstance(get_storage_backend("local"), LocalStorageBackend)
        with pytest.raises(ValueError, match="Unsupported storage backend"):
            get_storage_backend("gcs_invalid")

    def test_create_rate_limiter_defaults_to_in_memory(self):
        from app.core.rate_limit import SlidingWindowRateLimiter, create_rate_limiter

        limiter = create_rate_limiter(max_attempts=2, window_seconds=30, redis_url="")
        assert isinstance(limiter, SlidingWindowRateLimiter)


class TestBatchCCoverage:
    def test_sliding_window_rate_limiter_reset_and_limit(self):
        from app.core.rate_limit import SlidingWindowRateLimiter

        lim = SlidingWindowRateLimiter(max_attempts=2, window_seconds=60)
        assert lim.allow("k1")[0] is True
        assert lim.allow("k1")[0] is True
        allowed, retry_after = lim.allow("k1")
        assert allowed is False and retry_after >= 1
        lim.reset("k1")
        assert lim.allow("k1")[0] is True
        lim.reset()
        assert lim.allow("k1")[0] is True

    def test_redis_rate_limiter_allow_block_fallback_and_reset(self):
        from unittest.mock import MagicMock
        from app.core.rate_limit import RedisSlidingWindowRateLimiter

        lim = RedisSlidingWindowRateLimiter.__new__(RedisSlidingWindowRateLimiter)
        lim.max_attempts = 2
        lim.window_seconds = 60
        lim.prefix = "rl:"
        from app.core.rate_limit import SlidingWindowRateLimiter
        lim._fallback = SlidingWindowRateLimiter(2, 60)

        fake_redis = MagicMock()
        pipe = MagicMock()
        pipe.execute.side_effect = [[0, 1], [1, True], [0, 2]]
        fake_redis.pipeline.return_value = pipe
        lim._redis = fake_redis

        assert lim.allow("u1") == (True, 0)
        assert lim.allow("u1") == (False, 60)

        # Fallback to in-memory when Redis raises
        fake_redis.pipeline.side_effect = RuntimeError("conn refused")
        assert lim.allow("u2")[0] is True

        # Reset single key and all keys
        fake_redis.scan_iter.return_value = [b"rl:u1"]
        lim.reset("u1")
        fake_redis.delete.assert_called_with("rl:u1")
        lim.reset()
        fake_redis.delete.assert_called_with(b"rl:u1")

    def test_ocr_worker_sanitize_error(self):
        from app.services.ocr_worker import _sanitize_error

        assert _sanitize_error(ValueError("")) == "ValueError"
        long_msg = _sanitize_error(RuntimeError("x" * 300))
        assert long_msg.startswith("RuntimeError: ") and long_msg.endswith("…")

    def test_ocr_service_extract_text_mocked(self):
        from unittest.mock import MagicMock, patch
        from PIL import Image
        from app.services import ocr_service

        dummy_img = Image.new("RGB", (120, 80), color="white")
        with patch.object(ocr_service, "OCR_AVAILABLE", True), \
             patch.object(ocr_service.pytesseract, "image_to_string", return_value="LINE NO: 4\"-PW-100-A1A"), \
             patch.object(ocr_service.pytesseract, "image_to_data", return_value={"text": ["LINE", "A1A", ""], "conf": ["95", "bad", "-1"]}), \
             patch.object(ocr_service, "convert_from_path", return_value=[dummy_img]):
            text, wc = ocr_service.extract_text_with_confidence("/tmp/sample.pdf")
            assert "4\"-PW-100-A1A" in text
            assert wc == [("LINE", 95.0)]
            assert "4\"-PW-100-A1A" in ocr_service.extract_text("/tmp/sample.pdf")

        with patch.object(ocr_service, "OCR_AVAILABLE", True), \
             patch.object(ocr_service.Image, "open", return_value=dummy_img), \
             patch.object(ocr_service.pytesseract, "image_to_string", return_value="SPEC: A1A"), \
             patch.object(ocr_service.pytesseract, "image_to_data", side_effect=RuntimeError("no tsv")):
            text_img, wc_img = ocr_service.extract_text_with_confidence("/tmp/sample.png")
            assert "SPEC: A1A" in text_img
            assert wc_img == []

        with patch.object(ocr_service, "OCR_AVAILABLE", False):
            assert ocr_service.extract_text_with_confidence("/tmp/sample.png") == ("", [])

    def test_ocr_parsers_tesseract_extract_mocked(self):
        from unittest.mock import patch
        from app.services.ocr_parsers import TesseractOCRParser

        parser = TesseractOCRParser()
        with patch(
            "app.services.ocr_service.extract_text_with_confidence",
            return_value=("LINE NO: 4\"-PW-100-A1A\nSPEC: A1A\nSIZE: 4\"", [("A1A", 92.0)]),
        ):
            res = parser.extract("/tmp/mock.png")
        assert res.provider == "tesseract"
        assert res.fields["spec"] == "A1A"
        assert isinstance(res.confidence, dict)

    def test_s3_storage_backend_with_mock_client(self):
        from unittest.mock import MagicMock
        from app.services.storage import S3StorageBackend

        store = S3StorageBackend.__new__(S3StorageBackend)
        store.bucket = "test-bucket"
        store.region = "us-east-1"
        body = MagicMock()
        body.read.return_value = b"pdf-bytes"
        client = MagicMock()
        client.get_object.return_value = {"Body": body}
        store._client = lambda: client

        uri = store.save_bytes("iso/a.pdf", b"pdf-bytes")
        assert uri == "s3://test-bucket/iso/a.pdf"
        assert store.read_bytes("iso/a.pdf") == b"pdf-bytes"
        store.delete("iso/a.pdf")
        client.delete_object.assert_called_once_with(Bucket="test-bucket", Key="iso/a.pdf")


class TestVisionLLMOCRParser:
    def test_extract_parses_fenced_json_and_backfills_from_raw_text(self):
        import json
        from unittest.mock import MagicMock, patch
        from PIL import Image
        from app.services.ocr_parsers import VisionLLMOCRParser

        img = Image.new("RGB", (3000, 1000), color="white")
        with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
            img.save(tmp.name)
            model_json = {
                "raw_text": 'LINE NO: 4"-PW-300-A1A\nSPEC: A1A\nSIZE: 4"',
                "fields": {
                    "line_number": '4"-PW-300-A1A',
                    "pipe_size": None,
                    "spec": "A1A",
                    "weld_count": "6",
                    "revision": "1",
                },
                "confidence": {"line_number": 96.5, "spec": 115, "overall": -5},
            }
            api_resp = {
                "choices": [
                    {"message": {"content": f"```json\n{json.dumps(model_json)}\n```"}}
                ]
            }
            mock_http_resp = MagicMock()
            mock_http_resp.read.return_value = json.dumps(api_resp).encode("utf-8")
            mock_http_resp.__enter__.return_value = mock_http_resp

            parser = VisionLLMOCRParser(
                api_key="test-key-secret",
                model="gpt-4o-mini",
                base_url="https://example.com/v1/",
            )
            with patch("urllib.request.urlopen", return_value=mock_http_resp) as mock_open:
                res = parser.extract(tmp.name)

            req = mock_open.call_args[0][0]
            assert req.full_url == "https://example.com/v1/chat/completions"
            assert req.headers["Authorization"] == "Bearer test-key-secret"
            assert res.provider == "vision"
            assert res.fields["line_number"] == '4"-PW-300-A1A'
            assert res.fields["pipe_size"] == '4"'  # backfilled via regex
            assert res.fields["weld_count"] == 6
            assert res.confidence["spec"] == 100.0
            assert res.confidence["overall"] == 0.0

    def test_extract_rejects_bad_scheme_and_hides_secret_on_http_error(self):
        import urllib.error
        from unittest.mock import patch
        from PIL import Image
        from app.services.ocr_parsers import VisionLLMOCRParser

        bad = VisionLLMOCRParser(api_key="k", base_url="file:///etc/passwd")
        with pytest.raises(ValueError, match="http:// or https://"):
            bad.extract("/tmp/none.png")

        img = Image.new("RGB", (64, 64), color="white")
        with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
            img.save(tmp.name)
            parser = VisionLLMOCRParser(api_key="super-secret-xyz", base_url="https://api.openai.com/v1")
            http_err = urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", 401, "Unauthorized", {}, None)
            with patch("urllib.request.urlopen", side_effect=http_err):
                with pytest.raises(RuntimeError, match="HTTP 401") as exc_info:
                    parser.extract(tmp.name)
                assert "super-secret-xyz" not in str(exc_info.value)


class TestPyJWTAndStorageWiring:
    def test_pyjwt_roundtrip_expired_and_tampered(self):
        from datetime import timedelta
        from jwt.exceptions import PyJWTError
        from app.core.security import create_access_token, decode_token

        tok = create_access_token({"sub": "user-123"}, expires_delta=timedelta(minutes=5))
        assert decode_token(tok)["sub"] == "user-123"

        expired = create_access_token({"sub": "user-123"}, expires_delta=timedelta(seconds=-5))
        with pytest.raises(PyJWTError):
            decode_token(expired)

        with pytest.raises(PyJWTError):
            decode_token(tok + "tampered")

    def test_file_utils_s3_uri_helpers_and_upload(self):
        import io
        from unittest.mock import MagicMock, patch
        from fastapi import UploadFile
        from starlette.datastructures import Headers
        from app.config import settings
        from app.utils import file_utils

        assert file_utils._parse_s3_uri("/app/uploads/a.pdf") is None
        assert file_utils._parse_s3_uri("s3://my-bucket/iso/a.pdf") == ("my-bucket", "iso/a.pdf")
        with pytest.raises(ValueError, match="Malformed S3 URI"):
            file_utils._parse_s3_uri("s3://missing-key")

        fake_backend = MagicMock()
        fake_backend.save_bytes.return_value = "s3://qc-bucket/iso/doc.pdf"
        fake_backend.read_bytes.return_value = b"%PDF-1.4 fake"
        fake_backend.exists.return_value = True

        upload = UploadFile(
            file=io.BytesIO(b"%PDF-1.4 fake"),
            filename="doc.pdf",
            headers=Headers({"content-type": "application/pdf"}),
        )
        orig_backend = settings.STORAGE_BACKEND
        settings.STORAGE_BACKEND = "s3"
        try:
            with patch("app.services.storage.get_storage_backend", return_value=fake_backend):
                stored = file_utils.save_upload_file(upload, "iso", use_storage_backend=True)
            assert stored == "s3://qc-bucket/iso/doc.pdf"
            fake_backend.save_bytes.assert_called_once()
        finally:
            settings.STORAGE_BACKEND = orig_backend

        with patch("app.services.storage.S3StorageBackend", return_value=fake_backend):
            assert file_utils.stored_file_exists("s3://qc-bucket/iso/doc.pdf") is True
            assert file_utils.read_stored_bytes("s3://qc-bucket/iso/doc.pdf") == b"%PDF-1.4 fake"
            with file_utils.local_file_context("s3://qc-bucket/iso/doc.pdf") as tmp_path:
                assert tmp_path.endswith(".pdf")
                assert open(tmp_path, "rb").read() == b"%PDF-1.4 fake"
            file_utils.remove_file_safe("s3://qc-bucket/iso/doc.pdf")
            fake_backend.delete.assert_called_once_with("iso/doc.pdf")


class TestRedisOCRQueue:
    def test_enqueue_redis_pushes_json_payload(self):
        import json
        import uuid
        from unittest.mock import MagicMock
        from app.services import ocr_worker

        fake_redis = MagicMock()
        iso_id = uuid.uuid4()
        user_id = uuid.uuid4()

        mode = ocr_worker.enqueue_ocr_job(
            iso_id,
            user_id=user_id,
            redis_client=fake_redis,
            queue_name="test:ocr",
            mode="redis",
        )
        assert mode == "redis"
        fake_redis.rpush.assert_called_once()
        pushed_queue, pushed_payload = fake_redis.rpush.call_args.args
        assert pushed_queue == "test:ocr"
        assert json.loads(pushed_payload) == {
            "iso_id": str(iso_id),
            "user_id": str(user_id),
        }

    def test_enqueue_redis_falls_back_on_error_and_missing_url(self):
        import uuid
        from unittest.mock import MagicMock, patch
        from app.config import settings
        from app.services import ocr_worker

        iso_id = uuid.uuid4()
        user_id = uuid.uuid4()
        bg = MagicMock()

        # Unavailable Redis -> falls back to BackgroundTasks
        broken_redis = MagicMock()
        broken_redis.rpush.side_effect = ConnectionError("redis down")
        mode = ocr_worker.enqueue_ocr_job(
            iso_id,
            user_id=user_id,
            background_tasks=bg,
            redis_client=broken_redis,
            mode="redis",
        )
        assert mode == "background"
        bg.add_task.assert_called_once_with(ocr_worker.process_iso_ocr_job, iso_id, user_id)

        # Missing REDIS_URL + no BackgroundTasks -> runs inline sync
        orig_url = settings.REDIS_URL
        settings.REDIS_URL = ""
        try:
            with patch.object(ocr_worker, "process_iso_ocr_job", return_value=True) as mock_run:
                mode = ocr_worker.enqueue_ocr_job(iso_id, user_id=user_id, mode="redis")
            assert mode == "sync"
            mock_run.assert_called_once_with(iso_id, user_id=user_id)
        finally:
            settings.REDIS_URL = orig_url

    def test_enqueue_background_and_sync_modes(self):
        import uuid
        from unittest.mock import MagicMock, patch
        from app.services import ocr_worker

        iso_id = uuid.uuid4()
        bg = MagicMock()
        assert ocr_worker.enqueue_ocr_job(iso_id, background_tasks=bg, mode="background") == "background"
        bg.add_task.assert_called_once()

        with patch.object(ocr_worker, "process_iso_ocr_job", return_value=True) as mock_run:
            assert ocr_worker.enqueue_ocr_job(iso_id, mode="sync") == "sync"
            mock_run.assert_called_once_with(iso_id, user_id=None)

    def test_run_redis_worker_once_handles_empty_malformed_and_valid(self):
        import json
        import uuid
        from unittest.mock import MagicMock, patch
        from app.services import ocr_worker

        iso_id = uuid.uuid4()
        user_id = uuid.uuid4()

        # Empty pop
        fake_redis = MagicMock()
        fake_redis.blpop.return_value = None
        assert ocr_worker.run_redis_worker_once(redis_client=fake_redis, queue_name="q", timeout=1) is False

        # Malformed JSON
        fake_redis.blpop.return_value = (b"q", b"{not-json")
        assert ocr_worker.run_redis_worker_once(redis_client=fake_redis, queue_name="q", timeout=1) is False

        # Missing iso_id key
        fake_redis.blpop.return_value = (b"q", json.dumps({"user_id": str(user_id)}).encode())
        assert ocr_worker.run_redis_worker_once(redis_client=fake_redis, queue_name="q", timeout=1) is False

        # Valid payload (bytes)
        fake_redis.blpop.return_value = (
            b"q",
            json.dumps({"iso_id": str(iso_id), "user_id": str(user_id)}).encode(),
        )
        with patch.object(ocr_worker, "process_iso_ocr_job", return_value=True) as mock_run:
            assert ocr_worker.run_redis_worker_once(redis_client=fake_redis, queue_name="q", timeout=1) is True
            mock_run.assert_called_once_with(iso_id, user_id=user_id)

    def test_run_redis_worker_loop_requires_redis_url(self):
        from app.config import settings
        from app.services import ocr_worker

        orig_url = settings.REDIS_URL
        settings.REDIS_URL = ""
        try:
            with pytest.raises(RuntimeError, match="REDIS_URL must be configured"):
                ocr_worker.run_redis_worker_loop()
        finally:
            settings.REDIS_URL = orig_url

    def test_sanitize_error_edge_cases(self):
        from app.services.ocr_worker import _sanitize_error

        assert _sanitize_error(ValueError("")) == "ValueError"
        long_msg = "x" * 300
        sanitized = _sanitize_error(RuntimeError(long_msg))
        assert sanitized.startswith("RuntimeError: ")
        assert sanitized.endswith("…")
        assert len(sanitized) < 270
