"""
Rule Engine: applies validation rules against ISO drawing data,
Line List entries, and PMS entries.

Each rule returns a list of ValidationResult-compatible dicts.
"""
import re
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.bom import BOMEntry, BOMValidationStatus
from app.models.iso import ISODrawing
from app.models.line_list import LineListEntry, ValidationStatus
from app.models.pms import PMSEntry, PMSValidationStatus
from app.models.validation import RuleResult

_DN_TO_INCHES: dict[int, float] = {
    6: 0.125, 8: 0.25, 10: 0.375, 15: 0.5, 20: 0.75, 25: 1.0,
    32: 1.25, 40: 1.5, 50: 2.0, 65: 2.5, 80: 3.0, 90: 3.5,
    100: 4.0, 125: 5.0, 150: 6.0, 200: 8.0, 250: 10.0, 300: 12.0,
    350: 14.0, 400: 16.0, 450: 18.0, 500: 20.0, 600: 24.0,
    650: 26.0, 700: 28.0, 750: 30.0, 800: 32.0, 900: 36.0,
    1050: 42.0, 1200: 48.0,
}


def parse_pipe_size_inches(size: str | None) -> Optional[float]:
    """Convert common piping size formats (inch, fraction, DN) to nominal inches."""
    if not size:
        return None
    s = size.strip().upper()
    dn_match = re.search(r"\bDN\s*(\d+)\b", s)
    if dn_match:
        dn = int(dn_match.group(1))
        return _DN_TO_INCHES.get(dn, round(dn / 25.0, 3))
    # Mixed fraction like 1-1/2" or 1 1/2"
    mixed = re.match(r"^(\d+)[\s-]+(\d+)\s*/\s*(\d+)", s)
    if mixed and int(mixed.group(3)) != 0:
        return int(mixed.group(1)) + int(mixed.group(2)) / int(mixed.group(3))
    # Simple fraction like 1/2" or 3/4"
    frac = re.match(r"^(\d+)\s*/\s*(\d+)", s)
    if frac and int(frac.group(2)) != 0:
        return int(frac.group(1)) / int(frac.group(2))
    # Decimal/integer inches like 2", 4 INCH, 0.5
    num = re.search(r"(\d+(?:\.\d+)?)", s)
    if num:
        return float(num.group(1))
    return None


def is_size_in_range(size_str: str | None, range_str: str | None) -> Optional[bool]:
    """
    Return True if size_str falls inside PMS size_range, False if outside,
    or None if either value cannot be parsed.
    Supports: '1"-12"', 'DN25-DN300', '0.5" to 8"', '>=2"', '<=12"', '2", 4", 6"', or single '4"'.
    """
    size = parse_pipe_size_inches(size_str)
    if size is None or not range_str or not range_str.strip():
        return None

    r = range_str.strip().upper().replace("\u2013", "-").replace("\u2014", "-")
    # Inequality bounds
    ge_match = re.match(r"^>=\s*(.+)$", r)
    if ge_match:
        low = parse_pipe_size_inches(ge_match.group(1))
        return (size >= low) if low is not None else None
    le_match = re.match(r"^<=\s*(.+)$", r)
    if le_match:
        high = parse_pipe_size_inches(le_match.group(1))
        return (size <= high) if high is not None else None

    # Comma-separated explicit sizes
    if "," in r:
        vals = [parse_pipe_size_inches(p) for p in r.split(",")]
        vals = [v for v in vals if v is not None]
        if not vals:
            return None
        return any(abs(size - v) < 1e-3 for v in vals)

    # Range separated by 'TO' or '-' (avoid splitting mixed fractions like 1-1/2")
    range_parts = re.split(r"\s+TO\s+|\s*-\s*(?!(?:\d+/\d+))", r, maxsplit=1)
    if len(range_parts) == 2:
        low = parse_pipe_size_inches(range_parts[0])
        high = parse_pipe_size_inches(range_parts[1])
        if low is not None and high is not None:
            return min(low, high) - 1e-3 <= size <= max(low, high) + 1e-3

    # Single nominal size
    single = parse_pipe_size_inches(r)
    if single is not None:
        return abs(size - single) < 1e-3
    return None


def _make_result(iso_id, rule_name: str, result: str, message: str,
                 line_list_id=None, pms_id=None) -> dict:
    return {
        "iso_id": iso_id,
        "line_list_id": line_list_id,
        "pms_id": pms_id,
        "rule_name": rule_name,
        "result": result,
        "message": message,
    }


def run_validation(iso: ISODrawing, db: Session) -> list[dict[str, Any]]:
    """
    Run all validation rules for the given ISO drawing.
    Returns a list of result dicts ready to be stored.
    """
    results = []

    # Find matching line list entry by line number
    line_entry: LineListEntry | None = None
    if iso.line_number:
        line_entry = (
            db.query(LineListEntry)
            .filter(LineListEntry.line_number == iso.line_number)
            .order_by(LineListEntry.created_at.desc())
            .first()
        )

    # --- Rule 1: spec_match ---
    if line_entry:
        if iso.spec and line_entry.spec:
            if iso.spec.strip().upper() == line_entry.spec.strip().upper():
                results.append(_make_result(
                    iso.id, "spec_match", RuleResult.pass_.value,
                    f"Spec '{iso.spec}' matches Line List spec.",
                    line_list_id=line_entry.id,
                ))
            else:
                results.append(_make_result(
                    iso.id, "spec_match", RuleResult.fail.value,
                    f"Spec mismatch: ISO='{iso.spec}' vs LineList='{line_entry.spec}'.",
                    line_list_id=line_entry.id,
                ))
        else:
            results.append(_make_result(
                iso.id, "spec_match", RuleResult.warning.value,
                "Spec missing in ISO or Line List — cannot compare.",
                line_list_id=line_entry.id,
            ))
    else:
        results.append(_make_result(
            iso.id, "spec_match", RuleResult.warning.value,
            f"No Line List entry found for line number '{iso.line_number}'.",
        ))

    # --- Rule 2: size_match ---
    if line_entry:
        if iso.pipe_size and line_entry.pipe_size:
            iso_size = _normalize_size(iso.pipe_size)
            ll_size = _normalize_size(line_entry.pipe_size)
            iso_num = parse_pipe_size_inches(iso.pipe_size)
            ll_num = parse_pipe_size_inches(line_entry.pipe_size)
            matched = iso_size == ll_size or (
                iso_num is not None and ll_num is not None and abs(iso_num - ll_num) < 1e-3
            )
            if matched:
                results.append(_make_result(
                    iso.id, "size_match", RuleResult.pass_.value,
                    f"Pipe size '{iso.pipe_size}' matches Line List.",
                    line_list_id=line_entry.id,
                ))
            else:
                results.append(_make_result(
                    iso.id, "size_match", RuleResult.fail.value,
                    f"Size mismatch: ISO='{iso.pipe_size}' vs LineList='{line_entry.pipe_size}'.",
                    line_list_id=line_entry.id,
                ))
        else:
            results.append(_make_result(
                iso.id, "size_match", RuleResult.warning.value,
                "Pipe size missing in ISO or Line List — cannot compare.",
                line_list_id=line_entry.id,
            ))
    else:
        results.append(_make_result(
            iso.id, "size_match", RuleResult.warning.value,
            f"No Line List entry found for line number '{iso.line_number}' — cannot compare size.",
        ))

    # --- Rule 3: pms_spec_exists ---
    spec_to_check = (line_entry.spec if line_entry else None) or iso.spec
    pms_entry: PMSEntry | None = None
    if spec_to_check:
        pms_entry = (
            db.query(PMSEntry)
            .filter(PMSEntry.spec_code == spec_to_check.strip().upper())
            .order_by(PMSEntry.created_at.desc())
            .first()
        )
        if pms_entry:
            results.append(_make_result(
                iso.id, "pms_spec_exists", RuleResult.pass_.value,
                f"Spec '{spec_to_check}' found in PMS.",
                line_list_id=line_entry.id if line_entry else None,
                pms_id=pms_entry.id,
            ))
        else:
            results.append(_make_result(
                iso.id, "pms_spec_exists", RuleResult.fail.value,
                f"Spec '{spec_to_check}' NOT found in PMS.",
                line_list_id=line_entry.id if line_entry else None,
            ))
    else:
        results.append(_make_result(
            iso.id, "pms_spec_exists", RuleResult.warning.value,
            "No spec available to check against PMS.",
        ))

    # --- Rule 4: pms_material_valid ---
    if pms_entry:
        if pms_entry.material and pms_entry.material.strip():
            results.append(_make_result(
                iso.id, "pms_material_valid", RuleResult.pass_.value,
                f"PMS material '{pms_entry.material}' is valid for spec '{spec_to_check}'.",
                line_list_id=line_entry.id if line_entry else None,
                pms_id=pms_entry.id,
            ))
        else:
            results.append(_make_result(
                iso.id, "pms_material_valid", RuleResult.fail.value,
                f"PMS material is empty for spec '{spec_to_check}'.",
                pms_id=pms_entry.id,
            ))

    # --- Rule 5: pms_rating_check ---
    if pms_entry:
        if pms_entry.rating and pms_entry.rating.strip():
            results.append(_make_result(
                iso.id, "pms_rating_check", RuleResult.pass_.value,
                f"PMS rating '{pms_entry.rating}' is defined for spec '{spec_to_check}'.",
                line_list_id=line_entry.id if line_entry else None,
                pms_id=pms_entry.id,
            ))
        else:
            results.append(_make_result(
                iso.id, "pms_rating_check", RuleResult.fail.value,
                f"PMS rating is empty for spec '{spec_to_check}'.",
                pms_id=pms_entry.id,
            ))

    # --- Rule 6: pms_size_range_check ---
    if pms_entry and pms_entry.size_range and pms_entry.size_range.strip():
        size_to_check = iso.pipe_size or (line_entry.pipe_size if line_entry else None)
        if not size_to_check:
            results.append(_make_result(
                iso.id, "pms_size_range_check", RuleResult.warning.value,
                f"Pipe size missing — cannot check against PMS range '{pms_entry.size_range}'.",
                line_list_id=line_entry.id if line_entry else None,
                pms_id=pms_entry.id,
            ))
        else:
            in_range = is_size_in_range(size_to_check, pms_entry.size_range)
            if in_range is True:
                results.append(_make_result(
                    iso.id, "pms_size_range_check", RuleResult.pass_.value,
                    f"Pipe size '{size_to_check}' is within PMS range '{pms_entry.size_range}'.",
                    line_list_id=line_entry.id if line_entry else None,
                    pms_id=pms_entry.id,
                ))
            elif in_range is False:
                results.append(_make_result(
                    iso.id, "pms_size_range_check", RuleResult.fail.value,
                    f"Pipe size '{size_to_check}' is OUTSIDE PMS range '{pms_entry.size_range}'.",
                    line_list_id=line_entry.id if line_entry else None,
                    pms_id=pms_entry.id,
                ))
            else:
                results.append(_make_result(
                    iso.id, "pms_size_range_check", RuleResult.warning.value,
                    f"Could not compare size '{size_to_check}' against PMS range '{pms_entry.size_range}'.",
                    line_list_id=line_entry.id if line_entry else None,
                    pms_id=pms_entry.id,
                ))

    # --- Rule 7: routing_match (emitted when ISO carries routing metadata) ---
    if iso.from_equipment or iso.to_equipment:
        if line_entry and (line_entry.from_equipment or line_entry.to_equipment):
            mismatches = []
            if iso.from_equipment and line_entry.from_equipment:
                if iso.from_equipment.strip().lower() != line_entry.from_equipment.strip().lower():
                    mismatches.append(f"FROM '{iso.from_equipment}' vs '{line_entry.from_equipment}'")
            if iso.to_equipment and line_entry.to_equipment:
                if iso.to_equipment.strip().lower() != line_entry.to_equipment.strip().lower():
                    mismatches.append(f"TO '{iso.to_equipment}' vs '{line_entry.to_equipment}'")
            if mismatches:
                results.append(_make_result(
                    iso.id, "routing_match", RuleResult.fail.value,
                    f"Routing mismatch: {'; '.join(mismatches)}.",
                    line_list_id=line_entry.id,
                ))
            else:
                results.append(_make_result(
                    iso.id, "routing_match", RuleResult.pass_.value,
                    "ISO FROM/TO equipment routing matches Line List.",
                    line_list_id=line_entry.id,
                ))
        else:
            results.append(_make_result(
                iso.id, "routing_match", RuleResult.warning.value,
                "Line List entry missing routing metadata — cannot verify FROM/TO equipment.",
                line_list_id=line_entry.id if line_entry else None,
            ))

    # --- Rule 8: bom_pms_consistency (emitted when ISO has BOM entries) ---
    bom_summary = validate_bom_entries(iso, db)
    if bom_summary["total"] > 0:
        if bom_summary["mismatch"] == 0:
            results.append(_make_result(
                iso.id, "bom_pms_consistency", RuleResult.pass_.value,
                f"All {bom_summary['total']} BOM item(s) match PMS specifications.",
                pms_id=pms_entry.id if pms_entry else None,
            ))
        else:
            results.append(_make_result(
                iso.id, "bom_pms_consistency", RuleResult.fail.value,
                f"{bom_summary['mismatch']} of {bom_summary['total']} BOM item(s) failed PMS checks.",
                pms_id=pms_entry.id if pms_entry else None,
            ))

    # Update line_entry link & validation status
    if line_entry:
        line_entry.iso_id = iso.id
        has_fail = any(r["result"] == RuleResult.fail.value for r in results)
        line_entry.validation_status = ValidationStatus.mismatch if has_fail else ValidationStatus.valid
        if has_fail:
            line_entry.mismatch_fields = [
                r["rule_name"] for r in results if r["result"] == RuleResult.fail.value
            ]
        else:
            line_entry.mismatch_fields = []
        db.add(line_entry)

    # Update pms_entry validation status
    if pms_entry:
        pms_failed = any(
            r["rule_name"].startswith("pms_") and r["result"] == RuleResult.fail.value
            for r in results
        )
        pms_entry.validation_status = (
            PMSValidationStatus.mismatch if pms_failed else PMSValidationStatus.valid
        )
        db.add(pms_entry)

    return results


def validate_bom_entries(iso: ISODrawing, db: Session) -> dict[str, Any]:
    """
    Validate all BOMEntry rows belonging to an ISO drawing against PMS records.
    Updates each BOMEntry's validation_status and validation_message in place.
    """
    entries = db.query(BOMEntry).filter(BOMEntry.iso_id == iso.id).all()
    if not entries:
        return {"iso_id": str(iso.id), "total": 0, "valid": 0, "mismatch": 0, "items": []}

    valid_count = 0
    mismatch_count = 0
    item_reports: list[dict[str, Any]] = []

    for entry in entries:
        spec_code = (entry.spec or iso.spec or "").strip().upper()
        issues: list[str] = []
        if not spec_code:
            issues.append("Missing spec code")
            pms = None
        else:
            pms = (
                db.query(PMSEntry)
                .filter(PMSEntry.spec_code == spec_code)
                .order_by(PMSEntry.created_at.desc())
                .first()
            )
            if not pms:
                issues.append(f"Spec '{spec_code}' not found in PMS")

        if pms:
            if entry.pipe_size and pms.size_range and pms.size_range.strip():
                in_range = is_size_in_range(entry.pipe_size, pms.size_range)
                if in_range is False:
                    issues.append(f"Size '{entry.pipe_size}' outside PMS range '{pms.size_range}'")
            if entry.material and pms.material and entry.material.strip().lower() != pms.material.strip().lower():
                issues.append(f"Material '{entry.material}' != PMS '{pms.material}'")
            if entry.rating and pms.rating and entry.rating.strip().lower() != pms.rating.strip().lower():
                issues.append(f"Rating '{entry.rating}' != PMS '{pms.rating}'")

        if issues:
            entry.validation_status = BOMValidationStatus.mismatch.value
            entry.validation_message = "; ".join(issues)
            mismatch_count += 1
        else:
            entry.validation_status = BOMValidationStatus.valid.value
            entry.validation_message = f"Matches PMS spec '{spec_code}'."
            valid_count += 1
        db.add(entry)
        item_reports.append({
            "id": str(entry.id),
            "item_no": entry.item_no,
            "component_type": entry.component_type,
            "validation_status": entry.validation_status,
            "validation_message": entry.validation_message,
        })

    return {
        "iso_id": str(iso.id),
        "total": len(entries),
        "valid": valid_count,
        "mismatch": mismatch_count,
        "items": item_reports,
    }


def _normalize_size(size: str) -> str:
    """Normalize pipe size strings for comparison (strip quotes, spaces, lowercase)."""
    return size.strip().lower().replace('"', '').replace("'", "").replace(" ", "")
