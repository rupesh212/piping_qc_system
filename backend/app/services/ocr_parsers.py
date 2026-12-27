"""
Pluggable OCR parser interface and implementations.

- TesseractOCRParser (default): zero-GPU baseline with Pillow preprocessing and
  word-level confidence aggregation.
- VisionLLMOCRParser (optional): OpenAI-compatible HTTP chat/completions vision
  adapter supporting OpenAI, Gemini (/v1beta/openai), Ollama, vLLM, or any
  compatible gateway via VISION_OCR_BASE_URL.
"""
import base64
import io
import json
import re
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.config import settings

_VISION_FIELDS = (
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

_VISION_PROMPT = (
    "Extract piping isometric title-block data from this engineering drawing. "
    "Return ONLY valid JSON with keys: "
    '"raw_text" (string of visible title-block text), '
    '"fields" (object with keys line_number, pipe_size, spec, weld_count, revision, '
    "schedule, design_pressure, design_temperature, from_equipment, to_equipment; "
    "use null when absent and integer for weld_count), and "
    '"confidence" (object mapping each populated field name plus "overall" to a 0-100 number).'
)

_MAX_VISION_IMAGE_DIM = 2048


@dataclass
class OCRResult:
    raw_text: str
    fields: dict[str, Any] = field(default_factory=dict)
    confidence: dict[str, float] = field(default_factory=dict)
    provider: str = "tesseract"


class OCRParser(ABC):
    """Abstract base class for ISO drawing OCR/extraction backends."""

    name: str = "base"

    @abstractmethod
    def extract(self, file_path: str) -> OCRResult:
        """Extract raw text, structured piping fields, and per-field confidence (0-100)."""


class TesseractOCRParser(OCRParser):
    """Default Tesseract + Pillow preprocessing backend."""

    name = "tesseract"

    def extract(self, file_path: str) -> OCRResult:
        from app.services import ocr_service

        raw_text, word_confidences = ocr_service.extract_text_with_confidence(file_path)
        fields = ocr_service.parse_iso_data(raw_text)
        confidence = ocr_service.compute_field_confidence(fields, word_confidences)
        return OCRResult(
            raw_text=raw_text,
            fields=fields,
            confidence=confidence,
            provider=self.name,
        )


def _encode_drawing_to_data_url(file_path: str) -> str:
    """Render an image (or first PDF page) to a size-bounded base64 PNG data URL."""
    from PIL import Image

    suffix = Path(file_path).suffix.lower()
    if suffix == ".pdf":
        from pdf2image import convert_from_path

        pages = convert_from_path(file_path, dpi=200, first_page=1, last_page=1)
        if not pages:
            raise ValueError("PDF contains no renderable pages for Vision OCR.")
        img = pages[0]
    else:
        img = Image.open(file_path)

    img = img.convert("RGB")
    if max(img.size) > _MAX_VISION_IMAGE_DIM:
        img.thumbnail((_MAX_VISION_IMAGE_DIM, _MAX_VISION_IMAGE_DIM))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _parse_json_content(content: str) -> dict[str, Any]:
    """Parse JSON from a model response, stripping optional markdown code fences."""
    cleaned = content.strip()
    fence_match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    data = json.loads(cleaned)
    if not isinstance(data, dict):
        raise ValueError("Vision OCR response JSON must be an object.")
    return data


def _clamp_confidence(raw_conf: Any, fields: dict[str, Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    if isinstance(raw_conf, dict):
        for k, v in raw_conf.items():
            try:
                num = float(v)
            except (TypeError, ValueError):
                continue
            out[str(k)] = round(max(0.0, min(100.0, num)), 1)
    if "overall" not in out:
        vals = [out[f] for f in _VISION_FIELDS if f in out and fields.get(f) is not None]
        out["overall"] = round(sum(vals) / len(vals), 1) if vals else (85.0 if any(fields.get(f) is not None for f in _VISION_FIELDS) else 0.0)
    return out


class VisionLLMOCRParser(OCRParser):
    """OpenAI-compatible Vision LLM parser using stdlib HTTP (zero extra SDK deps)."""

    name = "vision"

    def __init__(
        self,
        api_key: str = "",
        model: str = "",
        base_url: str = "",
        timeout_seconds: Optional[int] = None,
    ):
        self.api_key = api_key or settings.VISION_OCR_API_KEY
        self.model = model or settings.VISION_OCR_MODEL
        self.base_url = (base_url or settings.VISION_OCR_BASE_URL or "https://api.openai.com/v1").rstrip("/")
        self.timeout_seconds = timeout_seconds if timeout_seconds is not None else settings.VISION_OCR_TIMEOUT_SECONDS

    def extract(self, file_path: str) -> OCRResult:
        if not self.api_key:
            raise RuntimeError(
                "Vision OCR provider selected but VISION_OCR_API_KEY is not configured. "
                "Set OCR_PROVIDER=tesseract or provide VISION_OCR_API_KEY."
            )
        if not self.base_url.startswith(("https://", "http://")):
            raise ValueError("VISION_OCR_BASE_URL must start with http:// or https://")

        data_url = _encode_drawing_to_data_url(file_path)
        payload = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _VISION_PROMPT},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
        }
        endpoint = f"{self.base_url}/chat/completions"
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Vision OCR endpoint returned HTTP {exc.code}.") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Vision OCR endpoint unreachable: {exc.reason}") from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("Vision OCR response missing choices[0].message.content.") from exc

        parsed = _parse_json_content(content)
        raw_text = str(parsed.get("raw_text") or "")
        llm_fields = parsed.get("fields") if isinstance(parsed.get("fields"), dict) else {}

        from app.services import ocr_service

        fallback_fields = ocr_service.parse_iso_data(raw_text) if raw_text else {}
        fields: dict[str, Any] = {}
        for key in _VISION_FIELDS:
            val = llm_fields.get(key)
            if val is None or (isinstance(val, str) and not val.strip()):
                val = fallback_fields.get(key)
            if key == "weld_count" and val is not None:
                try:
                    val = int(val)
                except (TypeError, ValueError):
                    val = fallback_fields.get("weld_count")
            fields[key] = val

        confidence = _clamp_confidence(parsed.get("confidence"), fields)
        return OCRResult(
            raw_text=raw_text,
            fields=fields,
            confidence=confidence,
            provider=self.name,
        )


def get_ocr_parser(provider_name: Optional[str] = None) -> OCRParser:
    """Return the configured OCRParser implementation."""
    name = (provider_name or settings.OCR_PROVIDER or "tesseract").strip().lower()
    if name == "tesseract":
        return TesseractOCRParser()
    if name == "vision":
        return VisionLLMOCRParser()
    raise ValueError(f"Unsupported OCR provider: '{name}'. Use 'tesseract' or 'vision'.")
