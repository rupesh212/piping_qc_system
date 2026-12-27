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
