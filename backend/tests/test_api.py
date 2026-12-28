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


def test_phase2_iso_crud_batch_validate_rule6_and_reports(client, admin_headers):
    headers, admin_id, _ = admin_headers
    suffix = uuid.uuid4().hex[:6].upper()
    line_no = f"L-P2-{suffix}"
    spec_code = f"P{suffix[:4]}"

    # Upload Line List + PMS with size_range via API (creates UploadBatch metadata)
    ll_xlsx = _make_xlsx_bytes(["Line Number", "Pipe Size", "Spec"], [[line_no, '14"', spec_code]])
    ll_res = client.post(
        "/api/v1/linelist/upload",
        headers=headers,
        files={"file": (f"ll_{suffix}.xlsx", ll_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert ll_res.status_code == 200, ll_res.text
    ll_batch = ll_res.json()["batch_id"]

    pms_xlsx = _make_xlsx_bytes(
        ["Spec Code", "Material", "Rating", "Size Range"],
        [[spec_code, "Carbon Steel", "150#", '1"-12"']],
    )
    pms_res = client.post(
        "/api/v1/pms/upload",
        headers=headers,
        files={"file": (f"pms_{suffix}.xlsx", pms_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert pms_res.status_code == 200, pms_res.text
    pms_batch = pms_res.json()["batch_id"]

    # Rich batch listing includes file_name and row_count
    ll_batches = client.get("/api/v1/linelist/", headers=headers).json()
    assert any(b["batch_id"] == ll_batch and b["file_name"] == f"ll_{suffix}.xlsx" and b["row_count"] == 1 for b in ll_batches)

    # Create ISO initially in error state, then PATCH to fix fields (becomes processed)
    db = SessionLocal()
    try:
        iso = ISODrawing(
            file_name=f"iso_{suffix}.pdf",
            file_path="/tmp/nonexistent_p2.pdf",
            uploaded_by=admin_id,
            project_name="Proj-P2",
            status=ISOStatus.error,
        )
        db.add(iso)
        db.commit()
        db.refresh(iso)
        iso_id = str(iso.id)
    finally:
        db.close()

    patched = client.patch(
        f"/api/v1/iso/{iso_id}",
        headers=headers,
        json={"line_number": line_no, "pipe_size": '14"', "spec": spec_code.lower(), "weld_count": 8},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["spec"] == spec_code
    assert patched.json()["status"] == "processed"

    # Batch validate triggers Rule 6 failure (14" outside 1"-12")
    bv = client.post("/api/v1/iso/validate-batch", headers=headers, json={"iso_ids": [iso_id]})
    assert bv.status_code == 200, bv.text
    assert bv.json()["validated_count"] == 1
    assert bv.json()["total_failed"] == 1

    # Persisted results include pms_size_range_check failure
    res_get = client.get(f"/api/v1/iso/{iso_id}/results", headers=headers)
    assert res_get.status_code == 200
    assert any(r["rule_name"] == "pms_size_range_check" and r["result"] == "fail" for r in res_get.json()["results"])

    # LineListEntry.iso_id populated & PMSEntry.validation_status updated
    db = SessionLocal()
    try:
        ll_row = db.query(LineListEntry).filter(LineListEntry.batch_id == ll_batch).first()
        pms_row = db.query(PMSEntry).filter(PMSEntry.batch_id == pms_batch).first()
        assert str(ll_row.iso_id) == iso_id
        assert pms_row.validation_status.value == "mismatch"
    finally:
        db.close()

    # Audit log API returns ISO_UPDATED and ISO_VALIDATE entries
    logs = client.get("/api/v1/audit-logs/?entity_type=iso&action=ISO_UPDATED", headers=headers)
    assert logs.status_code == 200
    assert any(item["entity_id"] == iso_id for item in logs.json()["items"])

    # Enhanced reports: XLSX validation-summary, multi-sheet qc-report, PMS CSV export
    xlsx_sum = client.get("/api/v1/reports/validation-summary?format=xlsx&project_name=Proj-P2", headers=headers)
    assert xlsx_sum.status_code == 200
    assert "spreadsheetml" in xlsx_sum.headers["content-type"]

    qc_rep = client.get("/api/v1/reports/qc-report?project_name=Proj-P2", headers=headers)
    assert qc_rep.status_code == 200
    assert "spreadsheetml" in qc_rep.headers["content-type"]

    pms_csv = client.get(f"/api/v1/reports/pms-export/{pms_batch}", headers=headers)
    assert pms_csv.status_code == 200
    assert spec_code in pms_csv.text

    # Delete ISO and batches via API
    assert client.delete(f"/api/v1/iso/{iso_id}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/linelist/{ll_batch}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/pms/{pms_batch}", headers=headers).status_code == 200


def test_phase3_probes_request_id_and_refresh_logout(client, admin_headers):
    _, admin_id, username = admin_headers
    from app.api.v1.auth import login_limiter
    from app.models.refresh_token import RefreshToken

    login_limiter.reset()

    live = client.get("/live")
    assert live.status_code == 200 and live.json()["status"] == "alive"
    assert "x-request-id" in live.headers

    custom_id = "req-test-12345"
    ready = client.get("/ready", headers={"X-Request-ID": custom_id})
    assert ready.status_code == 200 and ready.json()["database"] == "ok"
    assert ready.headers["x-request-id"] == custom_id

    # Login returns access_token + refresh_token and writes LOGIN_SUCCESS audit log
    login_res = client.post("/api/v1/auth/login", json={"username": username, "password": "TestPass123!"})
    assert login_res.status_code == 200, login_res.text
    rt1 = login_res.json()["refresh_token"]
    assert rt1

    # Refresh rotates token (old token becomes invalid)
    ref_res = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
    assert ref_res.status_code == 200, ref_res.text
    rt2 = ref_res.json()["refresh_token"]
    assert rt2 and rt2 != rt1
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt1}).status_code == 401

    # Logout revokes new token
    assert client.post("/api/v1/auth/logout", json={"refresh_token": rt2}).status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt2}).status_code == 401

    # Rate limiter triggers 429 after max attempts
    orig_max = login_limiter.max_attempts
    login_limiter.max_attempts = 2
    login_limiter.reset()
    try:
        assert client.post("/api/v1/auth/login", json={"username": username, "password": "bad"}).status_code == 401
        assert client.post("/api/v1/auth/login", json={"username": username, "password": "bad"}).status_code == 401
        throttled = client.post("/api/v1/auth/login", json={"username": username, "password": "bad"})
        assert throttled.status_code == 429
        assert "retry-after" in throttled.headers
    finally:
        login_limiter.max_attempts = orig_max
        login_limiter.reset()

    db = SessionLocal()
    try:
        db.query(RefreshToken).filter(RefreshToken.user_id == admin_id).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_phase4_revisions_routing_bom_welds_qr_and_worker(client, admin_headers):
    headers, admin_id, _ = admin_headers
    suffix = uuid.uuid4().hex[:6].upper()
    line_no = f"L-P4-{suffix}"
    spec_code = f"Q{suffix[:4]}"
    batch_id = f"batch-p4-{suffix}"

    db = SessionLocal()
    try:
        iso_v1 = ISODrawing(
            file_name=f"iso_v1_{suffix}.pdf",
            file_path="/tmp/nonexistent_v1.pdf",
            uploaded_by=admin_id,
            project_name="Proj-P4",
            line_number=line_no,
            pipe_size='4"',
            spec=spec_code,
            revision="0",
            from_equipment="Pump-1",
            to_equipment="HX-1",
            status=ISOStatus.processed,
        )
        iso_v2 = ISODrawing(
            file_name=f"iso_v2_{suffix}.pdf",
            file_path="/tmp/nonexistent_v2.pdf",
            uploaded_by=admin_id,
            project_name="Proj-P4",
            line_number=line_no,
            pipe_size='4"',
            spec=spec_code,
            revision="1",
            from_equipment="Pump-1",
            to_equipment="Vessel-9",  # intentional routing mismatch
            status=ISOStatus.processed,
        )
        ll = LineListEntry(
            batch_id=batch_id,
            line_number=line_no,
            pipe_size='4"',
            spec=spec_code,
            from_equipment="Pump-1",
            to_equipment="HX-1",
        )
        pms = PMSEntry(
            batch_id=batch_id,
            spec_code=spec_code,
            material="Carbon Steel",
            rating="150#",
            size_range='1"-12"',
        )
        db.add_all([iso_v1, iso_v2, ll, pms])
        db.commit()
        db.refresh(iso_v1)
        db.refresh(iso_v2)
        v1_id, v2_id = str(iso_v1.id), str(iso_v2.id)
    finally:
        db.close()

    # Link v2 superseding v1
    patch_res = client.patch(f"/api/v1/iso/{v2_id}", headers=headers, json={"supersedes_id": v1_id})
    assert patch_res.status_code == 200, patch_res.text
    assert client.get(f"/api/v1/iso/{v1_id}", headers=headers).json()["is_superseded"] is True

    # Revisions list & diff
    revs = client.get(f"/api/v1/iso/{v2_id}/revisions", headers=headers).json()
    assert {r["id"] for r in revs} >= {v1_id, v2_id}

    diff = client.get(f"/api/v1/iso/{v1_id}/diff/{v2_id}", headers=headers)
    assert diff.status_code == 200
    changed_map = {f["field"]: f for f in diff.json()["changed_fields"]}
    assert "revision" in changed_map and changed_map["to_equipment"]["new_value"] == "Vessel-9"

    # BOM CRUD + validation (1 valid, 1 mismatch size)
    b_ok = client.post(
        f"/api/v1/iso/{v2_id}/bom",
        headers=headers,
        json={"item_no": "1", "component_type": "Pipe", "pipe_size": '4"', "spec": spec_code, "material": "Carbon Steel", "rating": "150#", "quantity": 2},
    )
    b_bad = client.post(
        f"/api/v1/iso/{v2_id}/bom",
        headers=headers,
        json={"item_no": "2", "component_type": "Valve", "pipe_size": '16"', "spec": spec_code, "quantity": 1},
    )
    assert b_ok.status_code == 201 and b_bad.status_code == 201
    bom_val = client.post(f"/api/v1/iso/{v2_id}/bom/validate", headers=headers).json()
    assert bom_val["total"] == 2 and bom_val["valid"] == 1 and bom_val["mismatch"] == 1

    # Full ISO validate runs Rules 1-8 including routing_match & bom_pms_consistency failures
    val_res = client.post(f"/api/v1/iso/{v2_id}/validate", headers=headers)
    assert val_res.status_code == 200
    by_rule = {r["rule_name"]: r["result"] for r in val_res.json()["results"]}
    assert by_rule["routing_match"] == "fail"
    assert by_rule["bom_pms_consistency"] == "fail"

    # Weld tracking CRUD & NDT summary
    w1 = client.post(f"/api/v1/iso/{v2_id}/welds", headers=headers, json={"weld_number": "W-01", "weld_type": "BW", "ndt_method": "RT", "ndt_status": "accepted"})
    w2 = client.post(f"/api/v1/iso/{v2_id}/welds", headers=headers, json={"weld_number": "W-02", "weld_type": "SW", "ndt_method": "PT", "ndt_status": "pending"})
    assert w1.status_code == 201 and w2.status_code == 201
    w2_id = w2.json()["id"]
    assert client.patch(f"/api/v1/iso/{v2_id}/welds/{w2_id}", headers=headers, json={"ndt_status": "repair"}).status_code == 200
    wlist = client.get(f"/api/v1/iso/{v2_id}/welds", headers=headers).json()
    assert wlist["total"] == 2 and wlist["accepted"] == 1 and wlist["repair"] == 1

    # QR code SVG & status endpoint
    qr_res = client.get(f"/api/v1/iso/{v2_id}/qr", headers=headers)
    assert qr_res.status_code == 200 and "image/svg+xml" in qr_res.headers["content-type"]
    assert b"<svg" in qr_res.content

    st_res = client.get(f"/api/v1/iso/{v2_id}/status", headers=headers)
    assert st_res.status_code == 200 and st_res.json()["status"] == "processed"

    # Worker failure stores sanitized error_message without clobbering raw_ocr_text
    from unittest.mock import patch
    from app.services.ocr_worker import process_iso_ocr_job

    db = SessionLocal()
    try:
        iso_row = db.query(ISODrawing).filter(ISODrawing.id == uuid.UUID(v1_id)).first()
        iso_row.raw_ocr_text = "EXISTING_RAW_TEXT"
        db.commit()
        with patch("app.services.ocr_parsers.TesseractOCRParser.extract", side_effect=RuntimeError("boom")):
            ok = process_iso_ocr_job(iso_row.id, user_id=admin_id, db=db)
        assert ok is False
        db.refresh(iso_row)
        assert iso_row.status == ISOStatus.error
        assert iso_row.raw_ocr_text == "EXISTING_RAW_TEXT"
        assert "boom" in (iso_row.error_message or "")
    finally:
        db.close()

    # Clean up
    assert client.delete(f"/api/v1/iso/{v2_id}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/iso/{v1_id}", headers=headers).status_code == 200
    db = SessionLocal()
    try:
        db.query(LineListEntry).filter(LineListEntry.batch_id == batch_id).delete(synchronize_session=False)
        db.query(PMSEntry).filter(PMSEntry.batch_id == batch_id).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_batch_b_pdf_metrics_and_bom_import(client, admin_headers):
    headers, admin_id, _ = admin_headers
    from app.config import settings

    # PDF QA/QC dossier export
    pdf_res = client.get("/api/v1/reports/qc-report?format=pdf", headers=headers)
    assert pdf_res.status_code == 200, pdf_res.text
    assert "application/pdf" in pdf_res.headers["content-type"]
    assert pdf_res.content.startswith(b"%PDF")

    # Metrics endpoint (unprotected when token empty, Bearer-protected when set)
    m_res = client.get("/metrics")
    assert m_res.status_code == 200
    assert "http_requests_total" in m_res.text

    orig_token = settings.METRICS_TOKEN
    settings.METRICS_TOKEN = "metrics-secret"
    try:
        assert client.get("/metrics").status_code == 401
        ok = client.get("/metrics", headers={"Authorization": "Bearer metrics-secret"})
        assert ok.status_code == 200
    finally:
        settings.METRICS_TOKEN = orig_token

    # BOM bulk CSV import
    db = SessionLocal()
    try:
        iso = ISODrawing(
            file_name="bom_import_iso.pdf",
            file_path="/tmp/bom_import_iso.pdf",
            uploaded_by=admin_id,
            project_name="Proj-BOM",
            spec="A1B",
            status=ISOStatus.processed,
        )
        db.add(iso)
        db.commit()
        db.refresh(iso)
        iso_id = str(iso.id)
    finally:
        db.close()

    csv_bytes = b'Item,Component,Size,Material,Qty\n1,Pipe,4",Carbon Steel,4\n2,Valve,4",Carbon Steel,1\n'
    imp = client.post(
        f"/api/v1/iso/{iso_id}/bom/import",
        headers=headers,
        files={"file": ("bom.csv", csv_bytes, "text/csv")},
    )
    assert imp.status_code == 200, imp.text
    assert imp.json()["imported"] == 2
    assert len(client.get(f"/api/v1/iso/{iso_id}/bom", headers=headers).json()) == 2
    assert client.delete(f"/api/v1/iso/{iso_id}", headers=headers).status_code == 200


def test_users_crud_and_guards(client, admin_headers):
    headers, admin_id, _ = admin_headers
    suffix = uuid.uuid4().hex[:6]
    created = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "username": f"qa_{suffix}",
            "email": f"qa_{suffix}@example.com",
            "password": "StrongPassword123!",
            "role": "qa",
        },
    )
    assert created.status_code == 200, created.text
    uid = created.json()["id"]
    dup = client.post(
        "/api/v1/auth/register",
        headers=headers,
        json={
            "username": f"qa_{suffix}",
            "email": f"qa2_{suffix}@example.com",
            "password": "StrongPassword123!",
            "role": "qa",
        },
    )
    assert dup.status_code == 400

    # List & get
    listed = client.get("/api/v1/users/?skip=0&limit=50", headers=headers)
    assert listed.status_code == 200 and any(u["id"] == uid for u in listed.json())
    assert client.get(f"/api/v1/users/{uid}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/users/{uuid.uuid4()}", headers=headers).status_code == 404

    # Patch role + missing user
    patched = client.patch(f"/api/v1/users/{uid}", headers=headers, json={"role": "site"})
    assert patched.status_code == 200 and patched.json()["role"] == "site"
    assert client.patch(f"/api/v1/users/{uuid.uuid4()}", headers=headers, json={"role": "qa"}).status_code == 404

    # Deactivate guards & happy path
    assert client.delete(f"/api/v1/users/{admin_id}", headers=headers).status_code == 400
    assert client.delete(f"/api/v1/users/{uuid.uuid4()}", headers=headers).status_code == 404
    deact = client.delete(f"/api/v1/users/{uid}", headers=headers)
    assert deact.status_code == 200 and deact.json()["is_active"] is False
    assert client.delete(f"/api/v1/users/{uid}", headers=headers).status_code == 400


def test_dashboard_endpoints_and_pms_management(client, admin_headers):
    headers, admin_id, _ = admin_headers
    suffix = uuid.uuid4().hex[:6].upper()
    line_no = f"L-DASH-{suffix}"
    spec_code = f"D{suffix[:4]}"

    # PMS upload, list, search, 404, delete
    pms_bytes = _make_xlsx_bytes(
        ["Spec Code", "Material", "Rating", "Size Range", "End Connection"],
        [[spec_code, "Carbon Steel", "150#", '1"-12"', "BW"]],
    )
    up = client.post(
        "/api/v1/pms/upload",
        headers=headers,
        files={"file": ("pms.xlsx", pms_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert up.status_code == 200, up.text
    pms_batch = up.json()["batch_id"]

    batches = client.get("/api/v1/pms/", headers=headers)
    assert batches.status_code == 200 and any(b["batch_id"] == pms_batch for b in batches.json())

    search_res = client.get(f"/api/v1/pms/{pms_batch}?search={spec_code}", headers=headers)
    assert search_res.status_code == 200 and search_res.json()["total"] == 1
    assert client.get(f"/api/v1/pms/nonexistent-{suffix}", headers=headers).status_code == 404
    assert client.delete(f"/api/v1/pms/nonexistent-{suffix}", headers=headers).status_code == 404

    # Empty PMS file returns 422
    empty_bytes = _make_xlsx_bytes(["Spec Code", "Material", "Rating"], [])
    bad_up = client.post(
        "/api/v1/pms/upload",
        headers=headers,
        files={"file": ("empty.xlsx", empty_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert bad_up.status_code == 422

    # Populate ISO + LineList + fail result for dashboard endpoints
    db = SessionLocal()
    try:
        iso = ISODrawing(
            file_name=f"dash_{suffix}.pdf",
            file_path="/tmp/dash.pdf",
            uploaded_by=admin_id,
            line_number=line_no,
            pipe_size='4"',
            spec=spec_code,
            status=ISOStatus.processed,
        )
        ll = LineListEntry(
            batch_id=f"ll-dash-{suffix}",
            line_number=line_no,
            pipe_size='6"',
            spec=spec_code,
            validation_status=ValidationStatus.mismatch,
        )
        db.add_all([iso, ll])
        db.commit()
        db.refresh(iso)
        vr = ValidationResult(
            iso_id=iso.id,
            rule_name="size_match",
            result=RuleResult.fail,
            message="Size mismatch",
        )
        db.add(vr)
        db.commit()
        iso_id = str(iso.id)
    finally:
        db.close()

    assert client.get("/api/v1/dashboard/summary", headers=headers).status_code == 200
    errs = client.get("/api/v1/dashboard/errors?limit=10", headers=headers)
    assert errs.status_code == 200 and any(e["line_number"] == line_no for e in errs.json())
    ls = client.get("/api/v1/dashboard/line-status", headers=headers)
    assert ls.status_code == 200 and any(r["iso_id"] == iso_id and r["error_count"] >= 1 for r in ls.json())
    anom = client.get("/api/v1/dashboard/anomaly-report", headers=headers)
    assert anom.status_code == 200 and "summary" in anom.json()

    # Clean up
    assert client.delete(f"/api/v1/iso/{iso_id}", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/pms/{pms_batch}", headers=headers).status_code == 200
    db = SessionLocal()
    try:
        db.query(LineListEntry).filter(LineListEntry.batch_id == f"ll-dash-{suffix}").delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def test_ocr_worker_success_and_missing_iso(admin_headers):
    from unittest.mock import MagicMock, patch
    from app.services.ocr_parsers import OCRResult
    from app.services.ocr_worker import process_iso_ocr_job

    _, admin_id, _ = admin_headers
    assert process_iso_ocr_job(uuid.uuid4()) is False

    db = SessionLocal()
    try:
        iso = ISODrawing(
            file_name="worker_ok.pdf",
            file_path="/tmp/worker_ok.pdf",
            uploaded_by=admin_id,
            status=ISOStatus.queued,
        )
        db.add(iso)
        db.commit()
        db.refresh(iso)
        iso_id = iso.id
    finally:
        db.close()

    fake_parser = MagicMock()
    fake_parser.name = "tesseract"
    fake_parser.extract.return_value = OCRResult(
        raw_text="LINE NO: 4\"-PW-200-A1A",
        fields={"line_number": "4\"-PW-200-A1A", "pipe_size": '4"', "spec": "A1A", "revision": "B"},
        confidence={"overall": 0.91},
        provider="tesseract",
    )
    with patch("app.services.ocr_worker.get_ocr_parser", return_value=fake_parser):
        assert process_iso_ocr_job(iso_id, user_id=admin_id) is True

    db = SessionLocal()
    try:
        row = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
        assert row.status == ISOStatus.processed
        assert row.line_number == "4\"-PW-200-A1A"
        assert row.revision == "B"
        db.delete(row)
        db.commit()
    finally:
        db.close()


def test_audit_logs_filters_and_validation(client, admin_headers):
    from datetime import date, timedelta

    headers, admin_id, _ = admin_headers
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    # Date range + user_id + limit clamping
    res = client.get(
        f"/api/v1/audit-logs/?from_date={today}&to_date={tomorrow}&user_id={admin_id}&limit=500",
        headers=headers,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["limit"] == 200
    assert isinstance(body["items"], list)

    # ISO-8601 Z-suffixed timestamp
    res_z = client.get(
        f"/api/v1/audit-logs/?from_date={today}T00:00:00Z&to_date={tomorrow}T23:59:59Z",
        headers=headers,
    )
    assert res_z.status_code == 200

    # Invalid date returns 400
    bad = client.get("/api/v1/audit-logs/?from_date=not-a-date", headers=headers)
    assert bad.status_code == 400
    assert "Invalid date/datetime" in bad.json()["detail"]


def test_iso_upload_reprocess_and_file_download(client, admin_headers):
    import io
    import uuid
    from unittest.mock import patch
    from app.database import SessionLocal
    from app.models.iso import ISODrawing
    from app.services.ocr_parsers import OCRResult
    from app.utils.file_utils import remove_file_safe

    headers, _, _ = admin_headers
    fake_pdf = b"%PDF-1.4\n%coverage-test\n"

    class _FakeParser:
        name = "tesseract"

        def extract(self, _path):
            return OCRResult(
                raw_text='LINE 6"-CW-900-A1A',
                fields={"line_number": '6"-CW-900-A1A', "pipe_size": '6"', "spec": "A1A"},
                confidence={"overall": 0.9},
                provider="tesseract",
            )

    # Invalid supersedes_id returns 404
    bad_sup = client.post(
        "/api/v1/iso/upload",
        headers=headers,
        data={"project_name": "Proj-Cov", "supersedes_id": str(uuid.uuid4()), "sync": "true"},
        files={"file": ("cov.pdf", io.BytesIO(fake_pdf), "application/pdf")},
    )
    assert bad_sup.status_code == 404

    with patch("app.services.ocr_worker.get_ocr_parser", return_value=_FakeParser()):
        up = client.post(
            "/api/v1/iso/upload",
            headers=headers,
            data={"project_name": "Proj-Cov", "revision": "a", "sync": "true"},
            files={"file": ("cov.pdf", io.BytesIO(fake_pdf), "application/pdf")},
        )
    assert up.status_code == 200
    iso_id = up.json()["id"]
    assert up.json()["revision"] == "A"
    assert up.json()["status"] == "processed"

    # List filters: search + status + include_superseded=false
    lst = client.get(
        "/api/v1/iso/?search=CW-900&status=processed&include_superseded=false",
        headers=headers,
    )
    assert lst.status_code == 200
    assert any(item["id"] == iso_id for item in lst.json()["items"])

    # Invalid status filter returns 400
    assert client.get("/api/v1/iso/?status=bogus", headers=headers).status_code == 400

    # Download local file
    dl = client.get(f"/api/v1/iso/{iso_id}/file", headers=headers)
    assert dl.status_code == 200
    assert dl.content == fake_pdf

    # Reprocess sync
    with patch("app.services.ocr_worker.get_ocr_parser", return_value=_FakeParser()):
        rep = client.post(f"/api/v1/iso/{iso_id}/reprocess?sync=true", headers=headers)
    assert rep.status_code == 200
    assert rep.json()["status"] == "processed"

    # Reprocess & download 404 paths
    missing_id = str(uuid.uuid4())
    assert client.post(f"/api/v1/iso/{missing_id}/reprocess", headers=headers).status_code == 404
    assert client.get(f"/api/v1/iso/{missing_id}/file", headers=headers).status_code == 404

    # Mocked S3 download branch
    db = SessionLocal()
    orig_path = None
    try:
        row = db.query(ISODrawing).filter(ISODrawing.id == uuid.UUID(iso_id)).first()
        orig_path = row.file_path
        row.file_path = "s3://test-bucket/iso/cov.pdf"
        db.commit()
        with patch("app.api.v1.iso.read_stored_bytes", return_value=b"%PDF-s3"):
            s3_dl = client.get(f"/api/v1/iso/{iso_id}/file", headers=headers)
        assert s3_dl.status_code == 200
        assert s3_dl.content == b"%PDF-s3"

        with patch("app.api.v1.iso.read_stored_bytes", side_effect=FileNotFoundError("gone")):
            assert client.get(f"/api/v1/iso/{iso_id}/file", headers=headers).status_code == 404

        with patch("app.api.v1.iso.stored_file_exists", return_value=False):
            assert client.post(f"/api/v1/iso/{iso_id}/reprocess", headers=headers).status_code == 404

        db.delete(row)
        db.commit()
    finally:
        db.close()
        if orig_path:
            remove_file_safe(orig_path)


def test_engineering_bom_and_weld_crud_edge_cases(client, admin_headers):
    import uuid
    from app.database import SessionLocal
    from app.models.iso import ISODrawing, ISOStatus

    headers, admin_id, _ = admin_headers
    db = SessionLocal()
    iso_row = ISODrawing(
        file_name="eng-cov.pdf",
        file_path="/app/uploads/eng-cov.pdf",
        uploaded_by=admin_id,
        project_name="Proj-EngCov",
        line_number='4"-PW-888-A1A',
        pipe_size='4"',
        spec="A1A",
        status=ISOStatus.processed,
    )
    db.add(iso_row)
    db.commit()
    db.refresh(iso_row)
    iso_id = str(iso_row.id)
    db.close()

    try:
        # BOM create -> update -> delete + 404s
        b_create = client.post(
            f"/api/v1/iso/{iso_id}/bom",
            headers=headers,
            json={"item_no": "1", "component_type": "PIPE", "spec": "a1a", "pipe_size": '4"', "quantity": 2},
        )
        assert b_create.status_code == 201
        bom_id = b_create.json()["id"]

        b_patch = client.patch(
            f"/api/v1/iso/{iso_id}/bom/{bom_id}",
            headers=headers,
            json={"description": "Updated pipe", "spec": " b1b ", "quantity": 3},
        )
        assert b_patch.status_code == 200
        assert b_patch.json()["spec"] == "B1B"
        assert b_patch.json()["quantity"] == 3

        assert client.delete(f"/api/v1/iso/{iso_id}/bom/{bom_id}", headers=headers).status_code == 200
        missing_bom = str(uuid.uuid4())
        assert client.patch(f"/api/v1/iso/{iso_id}/bom/{missing_bom}", headers=headers, json={"quantity": 1}).status_code == 404
        assert client.delete(f"/api/v1/iso/{iso_id}/bom/{missing_bom}", headers=headers).status_code == 404

        # Weld create -> delete + 404
        w_create = client.post(
            f"/api/v1/iso/{iso_id}/welds",
            headers=headers,
            json={"weld_number": "W-901", "weld_type": "BW", "pipe_size": '4"'},
        )
        assert w_create.status_code == 201
        weld_id = w_create.json()["id"]
        assert client.delete(f"/api/v1/iso/{iso_id}/welds/{weld_id}", headers=headers).status_code == 200
        assert client.delete(f"/api/v1/iso/{iso_id}/welds/{uuid.uuid4()}", headers=headers).status_code == 404
    finally:
        db = SessionLocal()
        try:
            row = db.query(ISODrawing).filter(ISODrawing.id == uuid.UUID(iso_id)).first()
            if row:
                db.delete(row)
                db.commit()
        finally:
            db.close()


def test_linelist_and_reports_edge_cases(client, admin_headers):
    import io
    import pandas as pd

    headers, _, _ = admin_headers
    buf = io.BytesIO()
    df = pd.DataFrame(
        [
            {
                "line_number": '6"-LLCOV-101-A1A',
                "pipe_size": '6"',
                "spec": "A1A",
                "from_equipment": "P-10",
                "to_equipment": "V-20",
                "fluid": "CW",
            }
        ]
    )
    df.to_excel(buf, index=False)
    buf.seek(0)

    up = client.post(
        "/api/v1/linelist/upload",
        headers=headers,
        files={
            "file": (
                "ll_cov.xlsx",
                buf,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert up.status_code == 200
    batch_id = up.json()["batch_id"]

    try:
        # Search + status filter
        got = client.get(
            f"/api/v1/linelist/{batch_id}?search=LLCOV-101&status=pending",
            headers=headers,
        )
        assert got.status_code == 200
        assert got.json()["total"] == 1

        # Invalid status -> 400; missing batch -> 404
        assert client.get(f"/api/v1/linelist/{batch_id}?status=nope", headers=headers).status_code == 400
        assert client.get("/api/v1/linelist/does-not-exist", headers=headers).status_code == 404
        assert client.delete("/api/v1/linelist/does-not-exist", headers=headers).status_code == 404

        # Line list CSV export + missing batch 404s
        ll_csv = client.get(f"/api/v1/reports/line-list-export/{batch_id}", headers=headers)
        assert ll_csv.status_code == 200
        assert "LLCOV-101" in ll_csv.text
        assert client.get("/api/v1/reports/line-list-export/does-not-exist", headers=headers).status_code == 404
        assert client.get("/api/v1/reports/pms-export/does-not-exist", headers=headers).status_code == 404
    finally:
        client.delete(f"/api/v1/linelist/{batch_id}", headers=headers)

