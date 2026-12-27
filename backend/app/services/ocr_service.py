"""
OCR service: preprocesses ISO drawings (PDF or image) with Pillow, runs
Tesseract OCR with word-level confidence extraction, and applies extended
ASME/DIN piping title-block regex patterns.
"""
import re
from pathlib import Path
from typing import Any, Optional

try:
    import pytesseract
    from pdf2image import convert_from_path
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    try:
        from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    except ImportError:  # pragma: no cover
        Image = None


def preprocess_image(img, crop_title_block: bool = False):
    """
    Improve OCR readability for engineering ISO scans using pure Pillow:
    1. Correct EXIF orientation
    2. Optional bottom-right title-block crop (common ASME/ISO layout)
    3. Grayscale + autocontrast normalization
    4. Light median denoise + unsharp mask sharpening
    """
    if Image is None:
        return img

    processed = ImageOps.exif_transpose(img)
    if crop_title_block:
        w, h = processed.size
        processed = processed.crop((int(w * 0.5), int(h * 0.65), w, h))

    processed = ImageOps.grayscale(processed)
    processed = ImageOps.autocontrast(processed, cutoff=1)
    processed = processed.filter(ImageFilter.MedianFilter(size=3))
    processed = ImageEnhance.Sharpness(processed).enhance(1.6)
    return processed


def _run_tesseract_with_confidence(img) -> tuple[str, list[tuple[str, float]]]:
    """Run Tesseract image_to_string and collect per-word confidence scores."""
    text = pytesseract.image_to_string(img)
    word_confs: list[tuple[str, float]] = []
    try:
        data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        for token, conf in zip(data.get("text", []), data.get("conf", [])):
            tok = (token or "").strip()
            try:
                score = float(conf)
            except (TypeError, ValueError):
                continue
            if tok and score >= 0:
                word_confs.append((tok, score))
    except Exception:
        # Gracefully fall back if image_to_data fails on older Tesseract builds
        pass
    return text, word_confs


def extract_text_with_confidence(file_path: str) -> tuple[str, list[tuple[str, float]]]:
    if not OCR_AVAILABLE:
        return "", []
    suffix = Path(file_path).suffix.lower()
    texts: list[str] = []
    word_confs: list[tuple[str, float]] = []

    if suffix == ".pdf":
        images = convert_from_path(file_path, dpi=200)
        for img in images:
            pre = preprocess_image(img)
            t, wc = _run_tesseract_with_confidence(pre)
            texts.append(t)
            word_confs.extend(wc)
    else:
        img = Image.open(file_path)
        pre = preprocess_image(img)
        t, wc = _run_tesseract_with_confidence(pre)
        texts.append(t)
        word_confs.extend(wc)

        # Second pass focused on bottom-right title block for denser engineering drawings
        tb = preprocess_image(img, crop_title_block=True)
        tb_text, tb_wc = _run_tesseract_with_confidence(tb)
        if tb_text.strip():
            texts.append(tb_text)
            word_confs.extend(tb_wc)

    return "\n".join(texts), word_confs


def extract_text(file_path: str) -> str:
    text, _ = extract_text_with_confidence(file_path)
    return text


def _find_first(pattern: str, text: str, flags: int = re.IGNORECASE) -> Optional[str]:
    m = re.search(pattern, text, flags)
    return m.group(1).strip() if m else None


def parse_iso_data(raw_text: str) -> dict[str, Any]:
    """
    Extract structured piping fields from raw OCR text.

    Supports ASME/DIN title blocks including:
      LINE NO:   2"-PW-1001-A1A
      SIZE:      2" / 2 INCH / DN50 / 1-1/2"
      SPEC:      A1A / P1B
      SCHEDULE:  SCH 40 / STD / XS
      REV:       0 / A / B1
      PRESSURE:  150 PSIG / 10.5 BAR
      TEMP:      120 C / 250 F
      FROM / TO: Pump-1 / HX-1
      WELDS:     12 / WELD COUNT: 12
    """
    line_number = (
        _find_first(r"LINE\s*(?:NO|NUMBER|NUM)[:\s]+([A-Z0-9\-\"'./]+)", raw_text)
        or _find_first(r"\b(\d+(?:-\d+/\d+)?\"-[A-Z]{2,4}-\d{3,}-[A-Z0-9]+)\b", raw_text)
    )

    pipe_size = (
        _find_first(
            r"(?:NOM\.?\s*)?SIZE[:\s]+((?:DN\s*\d+)|(?:\d+[\s-]+\d+/\d+\"?)|(?:\d+/\d+\"?)|(?:\d+(?:\.\d+)?\"?(?:\s*INCH)?))",
            raw_text,
        )
        or _find_first(r"\b(DN\s*\d+|\d+[\s-]+\d+/\d+\s*\"|\d+(?:\.\d+)?\s*\")\b", raw_text)
    )

    spec = (
        _find_first(r"SPEC(?:IFICATION)?[:\s]+([A-Z0-9]{2,10})", raw_text)
        or _find_first(r"PIPING\s+CLASS[:\s]+([A-Z0-9]{2,10})", raw_text)
        or _find_first(r"LINE\s+CLASS[:\s]+([A-Z0-9]{2,10})", raw_text)
    )

    weld_count_str = (
        _find_first(r"WELD\s+(?:COUNT|NO|QTY)[:\s]+(\d+)", raw_text)
        or _find_first(r"(?:TOTAL\s+)?WELDS?[:\s]+(\d+)", raw_text)
    )
    weld_count = int(weld_count_str) if weld_count_str and weld_count_str.isdigit() else None

    revision = _find_first(r"\bREV(?:ISION)?\.?\s*(?:NO\.?)?[:\s]+([A-Z0-9]{1,5})\b", raw_text)

    schedule_match = re.search(
        r"\b(SCH(?:EDULE)?\.?[:\s]+(?:XXS|XS|STD|\d+[S]?))\b",
        raw_text,
        re.IGNORECASE,
    )
    if schedule_match:
        raw_sched = schedule_match.group(1).upper().replace(":", " ").replace(".", "")
        raw_sched = re.sub(r"\s+", " ", raw_sched).strip()
        schedule = re.sub(r"^SCHEDULE\s+", "SCH ", raw_sched)
    else:
        schedule = None

    design_pressure = _find_first(
        r"(?:DESIGN\s+)?PRESS(?:URE)?\.?[:\s]+([0-9]+(?:\.[0-9]+)?\s*(?:PSIG|PSI|BARG|BAR|KPA|MPA)?)",
        raw_text,
    )
    design_temperature = _find_first(
        r"(?:DESIGN\s+)?TEMP(?:ERATURE)?\.?[:\s]+(-?[0-9]+(?:\.[0-9]+)?\s*(?:°?\s*[CFK]|DEG\s*[CF])?)",
        raw_text,
    )

    from_equipment = _find_first(r"\bFROM[:\s]+([A-Z0-9][A-Z0-9\-_/.]{1,40})", raw_text)
    to_equipment = _find_first(r"\bTO[:\s]+([A-Z0-9][A-Z0-9\-_/.]{1,40})", raw_text)

    return {
        "line_number": line_number,
        "pipe_size": pipe_size,
        "spec": spec.upper() if spec else None,
        "weld_count": weld_count,
        "revision": revision.upper() if revision else None,
        "schedule": schedule.upper() if schedule else None,
        "design_pressure": design_pressure.strip() if design_pressure else None,
        "design_temperature": design_temperature.strip() if design_temperature else None,
        "from_equipment": from_equipment,
        "to_equipment": to_equipment,
    }


def compute_field_confidence(
    fields: dict[str, Any],
    word_confidences: list[tuple[str, float]] | None = None,
) -> dict[str, float]:
    """
    Estimate per-field OCR confidence (0.0 - 100.0).
    Uses matching Tesseract token confidences when available; otherwise assigns
    0.0 for missing fields and a conservative baseline for regex-matched fields.
    """
    confs = word_confidences or []
    scores: dict[str, float] = {}

    for key, value in fields.items():
        if value is None or str(value).strip() == "":
            scores[key] = 0.0
            continue
        val_str = str(value).strip().lower()
        val_tokens = {t for t in re.split(r"[\s\"'\-,/:]+", val_str) if t}
        matched = [
            c for tok, c in confs
            if tok.lower() == val_str or tok.lower() in val_tokens or val_str in tok.lower()
        ]
        if matched:
            scores[key] = round(sum(matched) / len(matched), 1)
        elif confs:
            # Fallback to document mean slightly discounted if exact token wasn't isolated
            scores[key] = round((sum(c for _, c in confs) / len(confs)) * 0.85, 1)
        else:
            scores[key] = 75.0

    present = [v for k, v in scores.items() if k != "overall" and v > 0]
    scores["overall"] = round(sum(present) / len(present), 1) if present else 0.0
    return scores
