"""Printable PDF QA/QC dossier generator using pure-Python ReportLab."""
import io
from datetime import datetime, timezone
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_qc_report_pdf(
    summary: dict[str, Any],
    isos: list[dict[str, Any]],
    validations: list[dict[str, Any]],
    project_name: str | None = None,
) -> bytes:
    """Build a landscape A4 QA/QC dossier PDF and return raw bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title="Piping QA/QC Dossier",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "DossierTitle",
        parent=styles["Heading1"],
        fontSize=18,
        textColor=colors.HexColor("#1e3a8a"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "DossierSub",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#4b5563"),
        spaceAfter=12,
    )
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=colors.HexColor("#1f2937"),
        spaceBefore=10,
        spaceAfter=6,
    )

    elements: list[Any] = []
    scope = project_name or "All Projects"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    elements.append(Paragraph("Piping QA/QC Validation Dossier", title_style))
    elements.append(Paragraph(f"Project Scope: {scope} | Generated: {ts}", subtitle_style))

    # KPI Summary table
    elements.append(Paragraph("Executive Summary", section_style))
    kpi_data = [
        ["Total ISOs", "Total Rules", "Passed", "Warnings", "Failed", "Pass Rate"],
        [
            str(summary.get("total_isos", len(isos))),
            str(summary.get("total_validations", len(validations))),
            str(summary.get("pass_count", 0)),
            str(summary.get("warning_count", 0)),
            str(summary.get("total_errors", 0)),
            f"{summary.get('pass_rate', 0.0)}%",
        ],
    ]
    kpi_table = Table(kpi_data, colWidths=[4.2 * cm] * 6)
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 10),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#eff6ff")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(kpi_table)
    elements.append(Spacer(1, 0.4 * cm))

    # ISO Drawings table
    elements.append(Paragraph(f"ISO Drawings ({len(isos)})", section_style))
    iso_rows = [["File Name", "Project", "Line Number", "Size", "Spec", "Rev", "Status"]]
    for item in isos[:100]:
        iso_rows.append(
            [
                str(item.get("file_name", ""))[:40],
                str(item.get("project_name", ""))[:24],
                str(item.get("line_number") or "-")[:26],
                str(item.get("pipe_size") or "-"),
                str(item.get("spec") or "-"),
                str(item.get("revision") or "-"),
                str(item.get("status", "")),
            ]
        )
    iso_table = Table(
        iso_rows,
        repeatRows=1,
        colWidths=[6.5 * cm, 4.0 * cm, 5.2 * cm, 2.3 * cm, 2.6 * cm, 2.0 * cm, 2.8 * cm],
    )
    iso_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(iso_table)
    elements.append(Spacer(1, 0.4 * cm))

    # Validation Results table
    elements.append(Paragraph(f"Validation Results ({len(validations)})", section_style))
    val_rows = [["Line Number", "Spec", "Rule", "Result", "Message"]]
    for row in validations[:200]:
        val_rows.append(
            [
                str(row.get("line_number") or "-")[:24],
                str(row.get("spec") or "-"),
                str(row.get("rule_name", "")),
                str(row.get("result", "")).upper(),
                str(row.get("message", ""))[:85],
            ]
        )
    val_table = Table(
        val_rows,
        repeatRows=1,
        colWidths=[4.2 * cm, 2.2 * cm, 4.0 * cm, 2.2 * cm, 12.8 * cm],
    )
    val_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#334155")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for idx, row in enumerate(validations[:200], start=1):
        res = str(row.get("result", "")).lower()
        if res == "fail":
            val_style.append(("TEXTCOLOR", (3, idx), (3, idx), colors.HexColor("#b91c1c")))
        elif res == "warning":
            val_style.append(("TEXTCOLOR", (3, idx), (3, idx), colors.HexColor("#b45309")))
        elif res == "pass":
            val_style.append(("TEXTCOLOR", (3, idx), (3, idx), colors.HexColor("#15803d")))
    val_table.setStyle(TableStyle(val_style))
    elements.append(val_table)

    doc.build(elements)
    return buf.getvalue()
