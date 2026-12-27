"""Phase 4 engineering endpoints: BOM management/validation, weld tracking, and QR code tags."""
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_qa_or_admin
from app.database import get_db
from app.models.bom import BOMEntry
from app.models.iso import ISODrawing
from app.models.user import User
from app.models.weld import NDTStatus, Weld
from app.schemas.engineering import (
    BOMEntryCreate,
    BOMEntryOut,
    BOMEntryUpdate,
    WeldCreate,
    WeldListOut,
    WeldOut,
    WeldUpdate,
)
from app.services import rule_engine
from app.services.audit_service import log_action
from app.services.qr_service import generate_qr_svg

router = APIRouter()

_VALID_NDT_STATUSES = {s.value for s in NDTStatus}


def _get_iso_or_404(iso_id: UUID, db: Session) -> ISODrawing:
    iso = db.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
    if not iso:
        raise HTTPException(status_code=404, detail="ISO not found")
    return iso


# ---------------------------------------------------------------------------
# Bill of Materials (BOM)
# ---------------------------------------------------------------------------


@router.get("/{iso_id}/bom", response_model=list[BOMEntryOut])
def list_bom_entries(
    iso_id: UUID,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    _get_iso_or_404(iso_id, db)
    return (
        db.query(BOMEntry)
        .filter(BOMEntry.iso_id == iso_id)
        .order_by(BOMEntry.created_at.asc())
        .all()
    )


@router.post("/{iso_id}/bom", response_model=BOMEntryOut, status_code=201)
def create_bom_entry(
    iso_id: UUID,
    payload: BOMEntryCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    iso = _get_iso_or_404(iso_id, db)
    entry = BOMEntry(
        iso_id=iso.id,
        item_no=payload.item_no.strip() if payload.item_no else None,
        component_type=payload.component_type.strip(),
        description=payload.description.strip() if payload.description else None,
        pipe_size=payload.pipe_size.strip() if payload.pipe_size else None,
        spec=payload.spec.strip().upper() if payload.spec else (iso.spec.upper() if iso.spec else None),
        material=payload.material.strip() if payload.material else None,
        rating=payload.rating.strip() if payload.rating else None,
        quantity=payload.quantity,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    log_action(
        db,
        action="BOM_CREATED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso.id),
        details={"bom_id": str(entry.id), "component_type": entry.component_type},
    )
    return entry


@router.patch("/{iso_id}/bom/{entry_id}", response_model=BOMEntryOut)
def update_bom_entry(
    iso_id: UUID,
    entry_id: UUID,
    payload: BOMEntryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    entry = (
        db.query(BOMEntry)
        .filter(BOMEntry.id == entry_id, BOMEntry.iso_id == iso_id)
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="BOM entry not found")

    for field in ("item_no", "component_type", "description", "pipe_size", "spec", "material", "rating", "quantity"):
        val = getattr(payload, field)
        if val is not None:
            if field == "spec" and isinstance(val, str):
                val = val.strip().upper()
            elif isinstance(val, str):
                val = val.strip()
            setattr(entry, field, val)

    db.add(entry)
    db.commit()
    db.refresh(entry)
    log_action(
        db,
        action="BOM_UPDATED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso_id),
        details={"bom_id": str(entry.id)},
    )
    return entry


@router.delete("/{iso_id}/bom/{entry_id}")
def delete_bom_entry(
    iso_id: UUID,
    entry_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    entry = (
        db.query(BOMEntry)
        .filter(BOMEntry.id == entry_id, BOMEntry.iso_id == iso_id)
        .first()
    )
    if not entry:
        raise HTTPException(status_code=404, detail="BOM entry not found")
    db.delete(entry)
    db.commit()
    log_action(
        db,
        action="BOM_DELETED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso_id),
        details={"bom_id": str(entry_id)},
    )
    return {"deleted": True, "id": str(entry_id)}


@router.post("/{iso_id}/bom/validate")
def validate_iso_bom(
    iso_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    iso = _get_iso_or_404(iso_id, db)
    summary = rule_engine.validate_bom_entries(iso, db)
    db.commit()
    log_action(
        db,
        action="BOM_VALIDATED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso.id),
        details={"total": summary["total"], "valid": summary["valid"], "mismatch": summary["mismatch"]},
    )
    return summary


@router.post("/{iso_id}/bom/import")
def import_bom_entries(
    iso_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    """Bulk-import BOM entries for an ISO drawing from CSV, XLSX, or XLS."""
    from pathlib import Path
    from app.services.excel_service import parse_bom_entries
    from app.utils.file_utils import remove_file_safe, sanitize_filename, save_upload_file

    iso = _get_iso_or_404(iso_id, db)
    safe_name = sanitize_filename(file.filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in {".csv", ".xlsx", ".xls"}:
        raise HTTPException(
            status_code=415,
            detail="Unsupported BOM file type. Upload a .csv, .xlsx, or .xls file.",
        )

    file_path = save_upload_file(file, "bom")
    try:
        rows = parse_bom_entries(file_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        raise HTTPException(status_code=400, detail="Could not parse BOM file.")
    finally:
        remove_file_safe(file_path)

    created: list[BOMEntry] = []
    for row in rows:
        entry = BOMEntry(
            iso_id=iso.id,
            item_no=row.get("item_no"),
            component_type=row["component_type"],
            description=row.get("description"),
            pipe_size=row.get("pipe_size"),
            spec=row.get("spec") or (iso.spec.upper() if iso.spec else None),
            material=row.get("material"),
            rating=row.get("rating"),
            quantity=row.get("quantity", 1),
        )
        db.add(entry)
        created.append(entry)
    db.commit()
    for entry in created:
        db.refresh(entry)

    log_action(
        db,
        action="BOM_IMPORTED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso.id),
        details={"file_name": safe_name, "imported": len(created)},
    )
    return {
        "imported": len(created),
        "items": [BOMEntryOut.model_validate(e).model_dump(mode="json") for e in created],
    }


# ---------------------------------------------------------------------------
# Weld & NDT Tracking
# ---------------------------------------------------------------------------


@router.get("/{iso_id}/welds", response_model=WeldListOut)
def list_welds(
    iso_id: UUID,
    ndt_status: Optional[str] = None,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    _get_iso_or_404(iso_id, db)
    all_welds = (
        db.query(Weld)
        .filter(Weld.iso_id == iso_id)
        .order_by(Weld.weld_number.asc())
        .all()
    )
    items = (
        [w for w in all_welds if w.ndt_status == ndt_status]
        if ndt_status
        else all_welds
    )
    return {
        "iso_id": iso_id,
        "total": len(all_welds),
        "pending": sum(1 for w in all_welds if w.ndt_status == NDTStatus.pending.value),
        "accepted": sum(1 for w in all_welds if w.ndt_status == NDTStatus.accepted.value),
        "rejected": sum(1 for w in all_welds if w.ndt_status == NDTStatus.rejected.value),
        "repair": sum(1 for w in all_welds if w.ndt_status == NDTStatus.repair.value),
        "items": items,
    }


@router.post("/{iso_id}/welds", response_model=WeldOut, status_code=201)
def create_weld(
    iso_id: UUID,
    payload: WeldCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    iso = _get_iso_or_404(iso_id, db)
    status_val = (payload.ndt_status or NDTStatus.pending.value).strip().lower()
    if status_val not in _VALID_NDT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid ndt_status: '{status_val}'")

    weld = Weld(
        iso_id=iso.id,
        weld_number=payload.weld_number.strip(),
        weld_type=payload.weld_type.strip().upper() if payload.weld_type else None,
        pipe_size=payload.pipe_size.strip() if payload.pipe_size else iso.pipe_size,
        welder_stamp=payload.welder_stamp.strip() if payload.welder_stamp else None,
        ndt_method=payload.ndt_method.strip().upper() if payload.ndt_method else None,
        ndt_status=status_val,
        inspection_date=payload.inspection_date,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(weld)
    db.commit()
    db.refresh(weld)
    log_action(
        db,
        action="WELD_CREATED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso.id),
        details={"weld_id": str(weld.id), "weld_number": weld.weld_number},
    )
    return weld


@router.patch("/{iso_id}/welds/{weld_id}", response_model=WeldOut)
def update_weld(
    iso_id: UUID,
    weld_id: UUID,
    payload: WeldUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    weld = (
        db.query(Weld)
        .filter(Weld.id == weld_id, Weld.iso_id == iso_id)
        .first()
    )
    if not weld:
        raise HTTPException(status_code=404, detail="Weld not found")

    if payload.ndt_status is not None:
        status_val = payload.ndt_status.strip().lower()
        if status_val not in _VALID_NDT_STATUSES:
            raise HTTPException(status_code=400, detail=f"Invalid ndt_status: '{status_val}'")
        weld.ndt_status = status_val

    for field in ("weld_number", "weld_type", "pipe_size", "welder_stamp", "ndt_method", "inspection_date", "notes"):
        val = getattr(payload, field)
        if val is not None:
            if field in ("weld_type", "ndt_method") and isinstance(val, str):
                val = val.strip().upper()
            elif isinstance(val, str):
                val = val.strip()
            setattr(weld, field, val)

    db.add(weld)
    db.commit()
    db.refresh(weld)
    log_action(
        db,
        action="WELD_UPDATED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso_id),
        details={"weld_id": str(weld.id), "ndt_status": weld.ndt_status},
    )
    return weld


@router.delete("/{iso_id}/welds/{weld_id}")
def delete_weld(
    iso_id: UUID,
    weld_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_qa_or_admin),
):
    weld = (
        db.query(Weld)
        .filter(Weld.id == weld_id, Weld.iso_id == iso_id)
        .first()
    )
    if not weld:
        raise HTTPException(status_code=404, detail="Weld not found")
    db.delete(weld)
    db.commit()
    log_action(
        db,
        action="WELD_DELETED",
        entity_type="iso",
        user_id=current_user.id,
        entity_id=str(iso_id),
        details={"weld_id": str(weld_id)},
    )
    return {"deleted": True, "id": str(weld_id)}


# ---------------------------------------------------------------------------
# QR Code Tag Generation
# ---------------------------------------------------------------------------


@router.get("/{iso_id}/qr")
def get_iso_qr_code(
    iso_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    iso = _get_iso_or_404(iso_id, db)
    base_url = str(request.base_url).rstrip("/")
    payload = f"piping-qc://iso/{iso.id}?line={iso.line_number or ''}&rev={iso.revision or ''}&src={base_url}"
    svg_bytes = generate_qr_svg(payload)
    return Response(
        content=svg_bytes,
        media_type="image/svg+xml",
        headers={
            "Content-Disposition": f'inline; filename="iso-{str(iso.id)[:8]}-qr.svg"',
            "Cache-Control": "public, max-age=300",
        },
    )
