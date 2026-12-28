from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.config import settings
from app.core.deps import get_current_user, require_qa_or_admin
from app.core.time import utcnow_naive
from app.database import get_db
from app.models.iso import ISODrawing, ISOStatus
from app.models.line_list import LineListEntry
from app.models.user import User
from app.models.validation import RuleResult, ValidationResult
from app.schemas.iso import (
    BatchValidateRequest,
    ISODetailOut,
    ISODiffField,
    ISODiffOut,
    ISOListOut,
    ISOOut,
    ISOStatusOut,
    ISOUpdate,
)
from app.services import ocr_worker, rule_engine
from app.services.audit_service import log_action
from app.utils.file_utils import (
    ALLOWED_IMAGE_TYPES,
    ALLOWED_PDF_TYPES,
    read_stored_bytes,
    remove_file_safe,
    sanitize_filename,
    save_upload_file,
    stored_file_exists,
    validate_file_type,
)

router = APIRouter()

ALLOWED_ISO_TYPES = ALLOWED_PDF_TYPES | ALLOWED_IMAGE_TYPES

_EDITABLE_FIELDS = (
    "project_name",
    "line_number",
    "pipe_size",
    "spec",
    "weld_count",
    "revision",
    "schedule",
    "design_pressure",
    "design_temperature",
    "from_equipment",
    "to_equipment",
)

_DIFF_FIELDS = (
    "line_number",
    "pipe_size",
    "spec",
    "weld_count",
    "revision",
    "schedule",
    "design_pressure",
    "design_temperature",
    "from_equipment",
    "to_equipment",
)


def _run_ocr_on_iso(iso: ISODrawing, db: Session, user_id: UUID | None = None) -> None:
    """Inline helper retained for synchronous reprocessing/testing."""
    ocr_worker.process_iso_ocr_job(iso.id, user_id=user_id, db=db)


def _run_single_validation(iso: ISODrawing, db: Session, user_id: UUID) -> dict:
    db.query(ValidationResult).filter(ValidationResult.iso_id == iso.id).delete()
    db.commit()

    result_dicts = rule_engine.run_validation(iso, db)
    for rd in result_dicts:
        db.add(ValidationResult(**rd))
    db.commit()

    pass_count = sum(1 for r in result_dicts if r["result"] == RuleResult.pass_.value)
    fail_count = sum(1 for r in result_dicts if r["result"] == RuleResult.fail.value)
    warn_count = sum(1 for r in result_dicts if r["result"] == RuleResult.warning.value)

    log_action(
        db,
        action="ISO_VALIDATE",
        entity_type="iso",
        user_id=user_id,
        entity_id=str(iso.id),
        details={"passed": pass_count, "failed": fail_count, "warnings": warn_count},
    )
    return {
        "iso_id": str(iso.id),
        "total_rules": len(result_dicts),
        "passed": pass_count,
        "failed": fail_count,
        "warnings": warn_count,
        "results": result_dicts,
    }


def _validation_counts(db: Session, iso_id: UUID) -> dict[str, int]:
    rows = db.query(ValidationResult).filter(ValidationResult.iso_id == iso_id).all()
    return {
        "total": len(rows),
        "passed": sum(1 for r in rows if r.result == RuleResult.pass_),
        "failed": sum(1 for r in rows if r.result == RuleResult.fail),
        "warnings": sum(1 for r in rows if r.result == RuleResult.warning),
    }


@router.post("/upload", response_model=ISOOut)
def upload_iso(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    project_name: str = Form(default=""),
    revision: Optional[str] = Form(default=None),
    supersedes_id: Optional[UUID] = Form(default=None),
    sync: bool = Form(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    validate_file_type(file, ALLOWED_ISO_TYPES)

    if supersedes_id:
        prev = db.query(ISODrawing).filter(ISODrawing.id == supersedes_id).first()
        if not prev:
            raise HTTPException(status_code=404, detail="Superseded ISO drawing not found")

    file_path = save_upload_file(file, "iso", use_storage_backend=True)
    safe_name = sanitize_filename(file.filename)
    use_async = (settings.OCR_QUEUE_MODE.lower() != "sync") and (not sync)

    try:
        iso = ISODrawing(
            file_name=safe_name,
            file_path=file_path,
            uploaded_by=current_user.id,
            project_name=project_name,
            revision=revision.strip().upper() if revision and revision.strip() else None,
            supersedes_id=supersedes_id,
            ocr_provider=settings.OCR_PROVIDER,
            status=ISOStatus.queued if use_async else ISOStatus.pending,
        )
        db.add(iso)
        if supersedes_id:
            prev = db.query(ISODrawing).filter(ISODrawing.id == supersedes_id).first()
            if prev:
                prev.is_superseded = True
                db.add(prev)
        db.commit()
        db.refresh(iso)
    except Exception:
        db.rollback()
        remove_file_safe(file_path)
        raise

    if use_async:
        queue_mode = ocr_worker.enqueue_ocr_job(
            iso.id, user_id=current_user.id, background_tasks=background_tasks
        )
    else:
        queue_mode = "sync"
        _run_ocr_on_iso(iso, db, user_id=current_user.id)
        db.refresh(iso)

    log_action(
        db,
        action="ISO_UPLOAD",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso.id),
        details={
            "file_name": iso.file_name,
            "project_name": iso.project_name,
            "status": iso.status.value,
            "async": use_async,
            "queue_mode": queue_mode,
            "supersedes_id": str(supersedes_id) if supersedes_id else None,
        },
    )
    return iso


@router.get("/", response_model=ISOListOut)
def list_isos(
    skip: int = 0,
    limit: int = 20,
    search: Optional[str] = None,
    status: Optional[str] = None,
    include_superseded: bool = True,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(ISODrawing)

    if not include_superseded:
        query = query.filter(ISODrawing.is_superseded.is_(False))

    if search:
        pattern = f"%{search}%"
        query = query.filter(
            ISODrawing.line_number.ilike(pattern)
            | ISODrawing.project_name.ilike(pattern)
            | ISODrawing.file_name.ilike(pattern)
        )

    if status:
        try:
            status_enum = ISOStatus(status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status value: '{status}'")
        query = query.filter(ISODrawing.status == status_enum)

    total = query.count()
    items = query.order_by(ISODrawing.created_at.desc()).offset(skip).limit(limit).all()
    return {"total": total, "skip": skip, "limit": limit, "items": items}


@router.get("/navisworks-sync")
def navisworks_sync(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    isos = db.query(ISODrawing).order_by(ISODrawing.created_at.desc()).all()

    stats_rows = (
        db.query(
            ValidationResult.iso_id,
            func.count(ValidationResult.id).label("total_rules"),
            func.sum(
                case((ValidationResult.result == RuleResult.pass_.value, 1), else_=0)
            ).label("pass_count"),
        )
        .group_by(ValidationResult.iso_id)
        .all()
    )
    stats_by_iso = {
        row.iso_id: (row.total_rules, int(row.pass_count or 0))
        for row in stats_rows
    }

    iso_data = []
    for iso in isos:
        total_rules, pass_count = stats_by_iso.get(iso.id, (0, 0))
        pass_rate = round((pass_count / total_rules) * 100.0, 2) if total_rules > 0 else 0.0

        iso_data.append(
            {
                "id": str(iso.id),
                "file_name": iso.file_name,
                "line_number": iso.line_number or "",
                "pipe_size": iso.pipe_size or "",
                "spec": iso.spec or "",
                "revision": iso.revision or "",
                "is_superseded": bool(iso.is_superseded),
                "weld_count": iso.weld_count if iso.weld_count is not None else 0,
                "status": iso.status.value,
                "validation_pass_rate": pass_rate,
            }
        )

    return {
        "sync_timestamp": datetime.now(timezone.utc).isoformat(),
        "isos": iso_data,
    }


@router.post("/validate-batch")
def validate_batch(
    payload: BatchValidateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    query = db.query(ISODrawing).filter(ISODrawing.status == ISOStatus.processed)
    if payload.iso_ids:
        query = query.filter(ISODrawing.id.in_(payload.iso_ids))
    isos = query.all()

    summaries = [_run_single_validation(iso, db, current_user.id) for iso in isos]
    return {
        "validated_count": len(summaries),
        "total_passed": sum(s["passed"] for s in summaries),
        "total_failed": sum(s["failed"] for s in summaries),
        "total_warnings": sum(s["warnings"] for s in summaries),
        "summaries": summaries,
    }


@router.get("/{iso_id}", response_model=ISODetailOut)
def get_iso(
    iso_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")
    return iso


@router.get("/{iso_id}/status", response_model=ISOStatusOut)
def get_iso_status(
    iso_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")
    return iso


@router.patch("/{iso_id}", response_model=ISODetailOut)
def update_iso(
    iso_id: UUID,
    payload: ISOUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")

    changes: dict = {}
    for field in _EDITABLE_FIELDS:
        new_val = getattr(payload, field)
        if new_val is not None:
            if field in ("spec", "revision", "schedule") and isinstance(new_val, str):
                new_val = new_val.strip().upper()
            elif isinstance(new_val, str):
                new_val = new_val.strip()
            old_val = getattr(iso, field)
            if new_val != old_val:
                changes[field] = {"from": old_val, "to": new_val}
                setattr(iso, field, new_val)

    if payload.supersedes_id is not None:
        if payload.supersedes_id == iso.id:
            raise HTTPException(status_code=400, detail="An ISO drawing cannot supersede itself")
        prev = db.query(ISODrawing).filter(ISODrawing.id == payload.supersedes_id).first()
        if not prev:
            raise HTTPException(status_code=404, detail="Superseded ISO drawing not found")
        if iso.supersedes_id != prev.id:
            changes["supersedes_id"] = {"from": str(iso.supersedes_id) if iso.supersedes_id else None, "to": str(prev.id)}
            iso.supersedes_id = prev.id
            prev.is_superseded = True
            db.add(prev)

    # Allow validating manually corrected ISOs even if OCR initially failed
    if changes and iso.status == ISOStatus.error and (iso.line_number or iso.spec or iso.pipe_size):
        iso.status = ISOStatus.processed
        iso.error_message = None
        iso.processed_at = utcnow_naive()

    if changes:
        db.add(iso)
        db.commit()
        db.refresh(iso)
        log_action(
            db,
            action="ISO_UPDATED",
            entity_type="iso",
            user_id=current_user.id,
            entity_id=str(iso.id),
            details=changes,
        )
    return iso


@router.get("/{iso_id}/revisions", response_model=list[ISOOut])
def list_iso_revisions(
    iso_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")

    seen: set[UUID] = {iso.id}
    related: list[ISODrawing] = [iso]

    # Walk backward along supersedes_id
    cur = iso
    while cur.supersedes_id and cur.supersedes_id not in seen:
        prev = db.query(ISODrawing).filter(ISODrawing.id == cur.supersedes_id).first()
        if not prev:
            break
        seen.add(prev.id)
        related.append(prev)
        cur = prev

    # Walk forward to any drawings superseding members in chain
    queue = list(related)
    while queue:
        node = queue.pop(0)
        newer = db.query(ISODrawing).filter(ISODrawing.supersedes_id == node.id).all()
        for n in newer:
            if n.id not in seen:
                seen.add(n.id)
                related.append(n)
                queue.append(n)

    # Also include drawings sharing the exact same non-empty line_number
    if iso.line_number:
        peers = db.query(ISODrawing).filter(ISODrawing.line_number == iso.line_number).all()
        for p in peers:
            if p.id not in seen:
                seen.add(p.id)
                related.append(p)

    related.sort(key=lambda r: r.created_at, reverse=True)
    return related


@router.get("/{iso_id}/diff/{other_id}", response_model=ISODiffOut)
def diff_iso_revisions(
    iso_id: UUID,
    other_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    base = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    other = db.query(ISODrawing).filter(ISODrawing.id == other_id).first()
    if not base or not other:
        raise HTTPException(status_code=404, detail="One or both ISO drawings not found")

    changed: list[ISODiffField] = []
    for field in _DIFF_FIELDS:
        old_val = getattr(base, field)
        new_val = getattr(other, field)
        if old_val != new_val:
            changed.append(ISODiffField(field=field, old_value=old_val, new_value=new_val))

    return ISODiffOut(
        base_iso_id=base.id,
        compare_iso_id=other.id,
        base_revision=base.revision,
        compare_revision=other.revision,
        changed_fields=changed,
        validation_summary={
            "base": _validation_counts(db, base.id),
            "compare": _validation_counts(db, other.id),
        },
    )


@router.post("/{iso_id}/reprocess", response_model=ISODetailOut)
def reprocess_iso(
    iso_id: UUID,
    background_tasks: BackgroundTasks,
    sync: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")
    if not stored_file_exists(iso.file_path):
        raise HTTPException(status_code=404, detail="Source drawing file not found")

    use_async = (settings.OCR_QUEUE_MODE.lower() != "sync") and (not sync)
    if use_async:
        iso.status = ISOStatus.queued
        iso.error_message = None
        db.add(iso)
        db.commit()
        db.refresh(iso)
        queue_mode = ocr_worker.enqueue_ocr_job(
            iso.id, user_id=current_user.id, background_tasks=background_tasks
        )
    else:
        queue_mode = "sync"
        _run_ocr_on_iso(iso, db, user_id=current_user.id)
        db.refresh(iso)

    log_action(
        db,
        action="ISO_REPROCESSED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso.id),
        details={"status": iso.status.value, "async": use_async, "queue_mode": queue_mode},
    )
    return iso


@router.get("/{iso_id}/file")
def download_iso_file(
    iso_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")

    safe_name = sanitize_filename(iso.file_name)
    if iso.file_path.startswith("s3://"):
        import mimetypes

        try:
            data = read_stored_bytes(iso.file_path)
        except Exception:
            raise HTTPException(status_code=404, detail="Drawing file not available")
        media_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        return Response(
            content=data,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{safe_name}"',
                "X-Content-Type-Options": "nosniff",
            },
        )

    upload_root = Path(settings.UPLOAD_DIR).resolve()
    file_path = Path(iso.file_path).resolve()
    if not file_path.is_relative_to(upload_root) or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Drawing file not available")

    return FileResponse(
        path=str(file_path),
        filename=safe_name,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/{iso_id}/results")
def get_iso_results(
    iso_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")

    rows = (
        db.query(ValidationResult)
        .filter(ValidationResult.iso_id == iso_id)
        .order_by(ValidationResult.rule_name)
        .all()
    )
    results = [
        {
            "id": str(r.id),
            "iso_id": str(r.iso_id),
            "rule_name": r.rule_name,
            "result": r.result.value if hasattr(r.result, "value") else str(r.result),
            "message": r.message,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
    return {
        "iso_id": str(iso_id),
        "total_rules": len(results),
        "passed": sum(1 for r in results if r["result"] == RuleResult.pass_.value),
        "failed": sum(1 for r in results if r["result"] == RuleResult.fail.value),
        "warnings": sum(1 for r in results if r["result"] == RuleResult.warning.value),
        "results": results,
    }


@router.delete("/{iso_id}")
def delete_iso(
    iso_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")

    file_path = iso.file_path
    file_name = iso.file_name

    db.query(ValidationResult).filter(ValidationResult.iso_id == iso_id).delete(synchronize_session=False)
    db.query(LineListEntry).filter(LineListEntry.iso_id == iso_id).update(
        {LineListEntry.iso_id: None}, synchronize_session=False
    )
    db.delete(iso)
    db.commit()
    remove_file_safe(file_path)

    log_action(
        db,
        action="ISO_DELETED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso_id),
        details={"file_name": file_name},
    )
    return {"deleted": True, "iso_id": str(iso_id)}


@router.post("/{iso_id}/validate")
def validate_iso(
    iso_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")
    if iso.status != ISOStatus.processed:
        raise HTTPException(status_code=400, detail="ISO must be in 'processed' state before validation")

    return _run_single_validation(iso, db, current_user.id)
