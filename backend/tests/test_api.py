"""Database-backed FastAPI integration tests (run against PostgreSQL in CI)."""
import io
import uuid

import openpyxl

from app.database import SessionLocal
from app.models.iso import ISODrawing, ISOStatus
from app.models.line_list import LineListEntry, ValidationStatus
from app.models.pms import PMSEntry
from app.models.validation import RuleResult, ValidationResult


def _make_xlsx_bytes(headers: list[str], rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_health(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_auth_login_and_me(client, admin_headers):
    headers, admin_id, username = admin_headers
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["id"] == str(admin_id)
    assert me.json()["username"] == username

    bad = client.post("/api/v1/auth/login", json={"username": username, "password": "wrong"})
    assert bad.status_code == 401


def test_admin_cannot_self_deactivate_via_patch(client, admin_headers):
    headers, admin_id, _ = admin_headers
    res = client.patch(f"/api/v1/users/{admin_id}", json={"is_active": False}, headers=headers)
    assert res.status_code == 400
    assert "own account" in res.json()["detail"].lower()


def test_register_rejects_short_password(client, admin_headers):
    headers, _, _ = admin_headers
    suffix = uuid.uuid4().hex[:6]
    res = client.post(
        "/api/v1/auth/register",
        json={"username": f"u_{suffix}", "email": f"u_{suffix}@example.com", "password": "short", "role": "qa"},
        headers=headers,
    )
    assert res.status_code == 422


def test_validate_iso_and_dashboard_summary_counts(client, admin_headers):
    headers, admin_id, _ = admin_headers
    suffix = uuid.uuid4().hex[:6].upper()
    line_no = f"L-PYTEST-{suffix}"
    spec_code = f"S{suffix[:4]}"
    batch_id = f"batch-{suffix}"

    db = SessionLocal()
    try:
        iso = ISODrawing(
            file_name="pytest_iso.pdf",
            file_path="/tmp/pytest_iso.pdf",
            uploaded_by=admin_id,
            line_number=line_no,
            pipe_size='4"',
            spec=spec_code,
            weld_count=10,
            status=ISOStatus.processed,
        )
        ll = LineListEntry(
            batch_id=batch_id,
            line_number=line_no,
            pipe_size='6"',  # intentional mismatch
            spec=spec_code,
        )
        pms = PMSEntry(
            batch_id=batch_id,
            spec_code=spec_code,
            material="Carbon Steel",
            rating="150#",
        )
        db.add_all([iso, ll, pms])
        db.commit()
        db.refresh(iso)
        db.refresh(ll)
        db.refresh(pms)

        val = client.post(f"/api/v1/iso/{iso.id}/validate", headers=headers)
        assert val.status_code == 200, val.text
        data = val.json()
        assert data["total_rules"] == 5
        assert data["passed"] == 4
        assert data["failed"] == 1
        assert data["warnings"] == 0

        # Confirm line list mismatch recorded
        db.refresh(ll)
        assert ll.validation_status == ValidationStatus.mismatch
        assert ll.mismatch_fields == ["size_match"]

        # Navisworks sync reflects exact pass rate (4/5 = 80.0%)
        nw = client.get("/api/v1/iso/navisworks-sync", headers=headers)
        assert nw.status_code == 200
        match = next(item for item in nw.json()["isos"] if item["id"] == str(iso.id))
        assert match["validation_pass_rate"] == 80.0

        # Re-run with matching size clears mismatch_fields
        ll.pipe_size = '4"'
        db.add(ll)
        db.commit()
        val2 = client.post(f"/api/v1/iso/{iso.id}/validate", headers=headers)
        assert val2.status_code == 200
        assert val2.json()["failed"] == 0
        db.refresh(ll)
        assert ll.validation_status == ValidationStatus.valid
        assert ll.mismatch_fields == []

        # Dashboard summary includes pass_count & warning_count
        summ = client.get("/api/v1/dashboard/summary", headers=headers)
        assert summ.status_code == 200
        s = summ.json()
        assert "pass_count" in s and "warning_count" in s
        assert s["total_validations"] == s["pass_count"] + s["warning_count"] + s["total_errors"]

        # Reports CSV succeeds
        csv_res = client.get("/api/v1/reports/validation-summary", headers=headers)
        assert csv_res.status_code == 200
        assert "text/csv" in csv_res.headers["content-type"]

        # Cleanup test rows created directly in this test
        db.query(ValidationResult).filter(ValidationResult.iso_id == iso.id).delete(synchronize_session=False)
        db.query(LineListEntry).filter(LineListEntry.id == ll.id).delete(synchronize_session=False)
        db.query(PMSEntry).filter(PMSEntry.id == pms.id).delete(synchronize_session=False)
        db.query(ISODrawing).filter(ISODrawing.id == iso.id).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_dashboard_summary_counts_warnings_separately(client, admin_headers):
    headers, admin_id, _ = admin_headers
    db = SessionLocal()
    try:
        iso = ISODrawing(
            file_name="warn_iso.pdf",
            file_path="/tmp/warn_iso.pdf",
            uploaded_by=admin_id,
            line_number="L-WARN-TEST",
            status=ISOStatus.processed,
        )
        db.add(iso)
        db.commit()
        db.refresh(iso)
        db.add(ValidationResult(iso_id=iso.id, rule_name="size_match", result=RuleResult.warning, message="w"))
        db.commit()

        before = client.get("/api/v1/dashboard/summary", headers=headers).json()
        assert before["warning_count"] >= 1

        db.query(ValidationResult).filter(ValidationResult.iso_id == iso.id).delete(synchronize_session=False)
        db.query(ISODrawing).filter(ISODrawing.id == iso.id).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_linelist_upload_accepts_octet_stream(client, admin_headers):
    headers, _, _ = admin_headers
    xlsx = _make_xlsx_bytes(
        ["Line Number", "Pipe Size", "Spec"],
        [[f"L-OS-{uuid.uuid4().hex[:5]}", '2"', "a1b"]],
    )
    res = client.post(
        "/api/v1/linelist/upload",
        headers=headers,
        files={"file": ("test.xlsx", xlsx, "application/octet-stream")},
    )
    assert res.status_code == 200, res.text
    batch_id = res.json()["batch_id"]
    assert res.json()["items"][0]["spec"] == "A1B"

    db = SessionLocal()
    try:
        db.query(LineListEntry).filter(LineListEntry.batch_id == batch_id).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()
