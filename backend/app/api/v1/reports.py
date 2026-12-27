"""
Reports router: CSV and Excel (.xlsx) export endpoints for validation results,
line list batches, PMS batches, and multi-sheet QC summary reports.
"""
import csv
import io
from datetime import datetime
from typing import Optional

import openpyxl
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models.iso import ISODrawing
from app.models.line_list import LineListEntry
from app.models.pms import PMSEntry
from app.models.user import User
from app.models.validation import RuleResult, ValidationResult

router = APIRouter()


def _parse_dt(value: Optional[str], end_of_day: bool = False) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.replace(tzinfo=None)
        elif end_of_day and len(value) == 10:
            dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
        return dt
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid date/datetime: '{value}'")


def _query_validation_rows(
    db: Session,
    project_name: Optional[str] = None,
    result: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
):
    query = db.query(ValidationResult, ISODrawing).join(
        ISODrawing, ISODrawing.id == ValidationResult.iso_id
    )
    if project_name:
        query = query.filter(ISODrawing.project_name.ilike(f"%{project_name}%"))
    if result:
        try:
            result_enum = RuleResult(result)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid result filter: '{result}'")
        query = query.filter(ValidationResult.result == result_enum.value)
    start_dt = _parse_dt(from_date)
    end_dt = _parse_dt(to_date, end_of_day=True)
    if start_dt:
        query = query.filter(ValidationResult.created_at >= start_dt)
    if end_dt:
        query = query.filter(ValidationResult.created_at <= end_dt)
    return query.order_by(ValidationResult.created_at.desc()).all()


@router.get("/validation-summary")
def validation_summary_export(
    project_name: Optional[str] = None,
    result: Optional[str] = None,
    from_date: Optional[str] = None,
    to_date: Optional[str] = None,
    format: str = "csv",
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """
    Export validation results as CSV (default) or Excel (.xlsx).
    Supports filtering by project_name, result (pass/fail/warning), from_date, to_date.
    """
    rows = _query_validation_rows(db, project_name, result, from_date, to_date)
    headers = [
        "iso_id", "project_name", "line_number", "pipe_size", "spec",
        "rule_name", "result", "message", "created_at",
    ]
    data_rows = [
        [
            str(r.iso_id),
            iso.project_name or "",
            iso.line_number or "",
            iso.pipe_size or "",
            iso.spec or "",
            r.rule_name,
            r.result.value if hasattr(r.result, "value") else str(r.result),
            r.message,
            r.created_at.isoformat() if r.created_at else "",
        ]
        for r, iso in rows
    ]

    if format.lower() == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Validation Summary"
        ws.append(headers)
        for row in data_rows:
            ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=validation_summary.xlsx"},
        )

    if format.lower() != "csv":
        raise HTTPException(status_code=400, detail="Unsupported format. Use 'csv' or 'xlsx'.")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(data_rows)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=validation_summary.csv"},
    )


@router.get("/qc-report")
def qc_report_export(
    project_name: Optional[str] = None,
    format: str = "xlsx",
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Export a QA/QC dossier as multi-sheet Excel (.xlsx, default) or printable PDF (format=pdf)."""
    iso_query = db.query(ISODrawing)
    if project_name:
        iso_query = iso_query.filter(ISODrawing.project_name.ilike(f"%{project_name}%"))
    isos = iso_query.order_by(ISODrawing.created_at.desc()).all()

    val_rows = _query_validation_rows(db, project_name=project_name)
    counts = dict(
        db.query(ValidationResult.result, func.count(ValidationResult.id))
        .group_by(ValidationResult.result)
        .all()
    )
    if project_name:
        counts = {
            RuleResult.pass_: sum(1 for r, _ in val_rows if r.result == RuleResult.pass_),
            RuleResult.warning: sum(1 for r, _ in val_rows if r.result == RuleResult.warning),
            RuleResult.fail: sum(1 for r, _ in val_rows if r.result == RuleResult.fail),
        }
    pass_count = counts.get(RuleResult.pass_, 0)
    warn_count = counts.get(RuleResult.warning, 0)
    fail_count = counts.get(RuleResult.fail, 0)
    total_val = pass_count + warn_count + fail_count
    pass_rate = round((pass_count / total_val * 100), 1) if total_val > 0 else 0.0

    fmt = format.lower().strip()
    if fmt == "pdf":
        from fastapi.responses import Response
        from app.services.pdf_service import generate_qc_report_pdf

        pdf_bytes = generate_qc_report_pdf(
            summary={
                "total_isos": len(isos),
                "total_validations": total_val,
                "pass_count": pass_count,
                "warning_count": warn_count,
                "total_errors": fail_count,
                "pass_rate": pass_rate,
            },
            isos=[
                {
                    "file_name": iso.file_name,
                    "project_name": iso.project_name or "",
                    "line_number": iso.line_number,
                    "pipe_size": iso.pipe_size,
                    "spec": iso.spec,
                    "revision": iso.revision,
                    "status": iso.status.value if hasattr(iso.status, "value") else str(iso.status),
                }
                for iso in isos
            ],
            validations=[
                {
                    "line_number": iso.line_number,
                    "spec": iso.spec,
                    "rule_name": r.rule_name,
                    "result": r.result.value if hasattr(r.result, "value") else str(r.result),
                    "message": r.message,
                }
                for r, iso in val_rows
            ],
            project_name=project_name,
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=piping_qc_dossier.pdf"},
        )
    if fmt != "xlsx":
        raise HTTPException(status_code=400, detail="Unsupported format. Use 'xlsx' or 'pdf'.")

    wb = openpyxl.Workbook()
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum.append(["Metric", "Value"])
    ws_sum.append(["Project Filter", project_name or "All"])
    ws_sum.append(["Total ISOs", len(isos)])
    ws_sum.append(["Total Validations", total_val])
    ws_sum.append(["Passed", pass_count])
    ws_sum.append(["Warnings", warn_count])
    ws_sum.append(["Failed", fail_count])
    ws_sum.append(["Pass Rate (%)", pass_rate])

    ws_iso = wb.create_sheet("ISO Drawings")
    ws_iso.append(["ID", "File Name", "Project", "Line No.", "Size", "Spec", "Welds", "Status", "Created At"])
    for iso in isos:
        ws_iso.append([
            str(iso.id),
            iso.file_name,
            iso.project_name or "",
            iso.line_number or "",
            iso.pipe_size or "",
            iso.spec or "",
            iso.weld_count if iso.weld_count is not None else "",
            iso.status.value if hasattr(iso.status, "value") else str(iso.status),
            iso.created_at.isoformat() if iso.created_at else "",
        ])

    ws_val = wb.create_sheet("Validation Results")
    ws_val.append(["ISO ID", "Line No.", "Rule", "Result", "Message", "Created At"])
    for r, iso in val_rows:
        ws_val.append([
            str(r.iso_id),
            iso.line_number or "",
            r.rule_name,
            r.result.value if hasattr(r.result, "value") else str(r.result),
            r.message,
            r.created_at.isoformat() if r.created_at else "",
        ])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=piping_qc_report.xlsx"},
    )


@router.get("/line-list-export/{batch_id}")
def line_list_export_csv(
    batch_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Export all line list entries for a given batch as a CSV file."""
    entries = (
        db.query(LineListEntry)
        .filter(LineListEntry.batch_id == batch_id)
        .order_by(LineListEntry.created_at)
        .all()
    )
    if not entries:
        raise HTTPException(status_code=404, detail="Batch not found")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "batch_id", "iso_id", "line_number", "pipe_size", "spec",
        "from_equipment", "to_equipment", "fluid", "validation_status", "mismatch_fields", "created_at",
    ])
    for entry in entries:
        writer.writerow([
            str(entry.id),
            entry.batch_id,
            str(entry.iso_id) if entry.iso_id else "",
            entry.line_number,
            entry.pipe_size,
            entry.spec,
            entry.from_equipment or "",
            entry.to_equipment or "",
            entry.fluid or "",
            entry.validation_status.value if hasattr(entry.validation_status, "value") else str(entry.validation_status),
            ",".join(entry.mismatch_fields) if entry.mismatch_fields else "",
            entry.created_at.isoformat() if entry.created_at else "",
        ])

    output.seek(0)
    safe_batch_id = batch_id.replace("/", "_").replace("\\", "_")
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=line_list_{safe_batch_id}.csv"},
    )


@router.get("/pms-export/{batch_id}")
def pms_export_csv(
    batch_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Export all PMS entries for a given batch as a CSV file."""
    entries = (
        db.query(PMSEntry)
        .filter(PMSEntry.batch_id == batch_id)
        .order_by(PMSEntry.created_at)
        .all()
    )
    if not entries:
        raise HTTPException(status_code=404, detail="PMS batch not found")

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "batch_id", "spec_code", "material", "rating",
        "size_range", "end_conn", "validation_status", "created_at",
    ])
    for entry in entries:
        writer.writerow([
            str(entry.id),
            entry.batch_id,
            entry.spec_code,
            entry.material,
            entry.rating,
            entry.size_range or "",
            entry.end_conn or "",
            entry.validation_status.value if hasattr(entry.validation_status, "value") else str(entry.validation_status),
            entry.created_at.isoformat() if entry.created_at else "",
        ])

    output.seek(0)
    safe_batch_id = batch_id.replace("/", "_").replace("\\", "_")
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=pms_{safe_batch_id}.csv"},
    )
