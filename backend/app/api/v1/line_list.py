import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_qa_or_admin
from app.database import get_db
from app.models.line_list import LineListEntry, ValidationStatus
from app.models.upload_batch import BatchType, UploadBatch
from app.models.user import User
from app.models.validation import ValidationResult
from app.schemas.line_list import LineListBatchOut
from app.services.audit_service import log_action
from app.services.excel_service import parse_line_list
from app.utils.file_utils import (
    ALLOWED_EXCEL_TYPES,
    remove_file_safe,
    sanitize_filename,
    save_upload_file,
    validate_file_type,
)

router = APIRouter()


@router.post("/upload", response_model=LineListBatchOut)
def upload_line_list(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    validate_file_type(file, ALLOWED_EXCEL_TYPES)
    file_path = save_upload_file(file, "linelist")
    safe_name = sanitize_filename(file.filename)

    try:
        rows = parse_line_list(file_path)
    except Exception as e:
        remove_file_safe(file_path)
        raise HTTPException(status_code=422, detail=f"Failed to parse Excel file: {e}")

    if not rows:
        remove_file_safe(file_path)
        raise HTTPException(status_code=422, detail="No valid rows found in the Excel file")

    batch_id = str(uuid.uuid4())
    entries = []
    try:
        for row in rows:
            if row.get("spec"):
                row["spec"] = row["spec"].upper()
            entry = LineListEntry(batch_id=batch_id, **row)
            db.add(entry)
            entries.append(entry)

        meta = UploadBatch(
            batch_id=batch_id,
            batch_type=BatchType.linelist,
            file_name=safe_name,
            row_count=len(entries),
            uploaded_by=current_user.id,
        )
        db.add(meta)
        db.commit()
        for e in entries:
            db.refresh(e)
    except Exception:
        db.rollback()
        remove_file_safe(file_path)
        raise

    log_action(
        db,
        action="LINELIST_UPLOAD",
        entity_type="line_list",
        user_id=current_user.id,
        entity_id=batch_id,
        details={"file_name": safe_name, "total_entries": len(entries)},
    )
    return {"batch_id": batch_id, "total": len(entries), "skip": 0, "limit": len(entries), "items": entries}


@router.get("/", response_model=list[dict])
def list_batches(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    meta_rows = (
        db.query(UploadBatch)
        .filter(UploadBatch.batch_type == BatchType.linelist)
        .order_by(UploadBatch.created_at.desc())
        .all()
    )
    meta_by_id = {m.batch_id: m for m in meta_rows}

    agg_rows = (
        db.query(
            LineListEntry.batch_id,
            func.count(LineListEntry.id).label("row_count"),
            func.min(LineListEntry.created_at).label("created_at"),
        )
        .group_by(LineListEntry.batch_id)
        .all()
    )
    agg_by_id = {r.batch_id: (r.row_count, r.created_at) for r in agg_rows}

    user_ids = {m.uploaded_by for m in meta_rows if m.uploaded_by}
    usernames = (
        {u.id: u.username for u in db.query(User).filter(User.id.in_(user_ids)).all()}
        if user_ids
        else {}
    )

    out = []
    seen = set()
    for m in meta_rows:
        seen.add(m.batch_id)
        row_count = agg_by_id[m.batch_id][0] if m.batch_id in agg_by_id else m.row_count
        out.append({
            "batch_id": m.batch_id,
            "file_name": m.file_name,
            "row_count": row_count,
            "uploaded_by": usernames.get(m.uploaded_by),
            "created_at": m.created_at.isoformat() if m.created_at else None,
        })
    # Include legacy batches created before upload_batches table existed
    for batch_id, (row_count, created_at) in agg_by_id.items():
        if batch_id not in seen:
            out.append({
                "batch_id": batch_id,
                "file_name": None,
                "row_count": row_count,
                "uploaded_by": None,
                "created_at": created_at.isoformat() if created_at else None,
            })
    return out


@router.delete("/{batch_id}")
def delete_batch(
    batch_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    entry_ids = [
        r[0] for r in db.query(LineListEntry.id).filter(LineListEntry.batch_id == batch_id).all()
    ]
    meta = (
        db.query(UploadBatch)
        .filter(UploadBatch.batch_id == batch_id, UploadBatch.batch_type == BatchType.linelist)
        .first()
    )
    if not entry_ids and not meta:
        raise HTTPException(status_code=404, detail="Batch not found")

    if entry_ids:
        db.query(ValidationResult).filter(ValidationResult.line_list_id.in_(entry_ids)).update(
            {ValidationResult.line_list_id: None}, synchronize_session=False
        )
        db.query(LineListEntry).filter(LineListEntry.batch_id == batch_id).delete(synchronize_session=False)
    if meta:
        db.delete(meta)
    db.commit()

    log_action(
        db,
        action="LINELIST_BATCH_DELETED",
        entity_type="line_list",
        user_id=current_user.id,
        entity_id=batch_id,
        details={"deleted_rows": len(entry_ids)},
    )
    return {"deleted": True, "batch_id": batch_id, "deleted_rows": len(entry_ids)}


@router.get("/{batch_id}", response_model=LineListBatchOut)
def get_batch(
    batch_id: str,
    skip: int = 0,
    limit: int = 50,
    search: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = db.query(LineListEntry).filter(LineListEntry.batch_id == batch_id)

    if search:
        pattern = f"%{search}%"
        query = query.filter(LineListEntry.line_number.ilike(pattern))

    if status:
        try:
            status_enum = ValidationStatus(status)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status value: '{status}'")
        query = query.filter(LineListEntry.validation_status == status_enum)

    total = query.count()
    if total == 0 and not search and not status:
        raise HTTPException(status_code=404, detail="Batch not found")

    entries = query.order_by(LineListEntry.created_at).offset(skip).limit(limit).all()
    return {"batch_id": batch_id, "total": total, "skip": skip, "limit": limit, "items": entries}
