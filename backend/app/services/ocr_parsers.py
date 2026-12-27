"""
Pluggable OCR parser interface and implementations.

- TesseractOCRParser (default): zero-GPU baseline with Pillow preprocessing and
  word-level confidence aggregation.
- VisionLLMOCRParser (optional): feature-flagged placeholder ready for Vision LLM
  APIs when OCR_PROVIDER=vision and VISION_OCR_API_KEY is configured.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional

from app.config import settings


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


class VisionLLMOCRParser(OCRParser):
    """Feature-flagged Vision LLM parser stub for title-block / BOM extraction."""

    name = "vision"

    def __init__(self, api_key: str = "", model: str = ""):
        self.api_key = api_key or settings.VISION_OCR_API_KEY
        self.model = model or settings.VISION_OCR_MODEL

    def extract(self, file_path: str) -> OCRResult:
        if not self.api_key:
            raise RuntimeError(
                "Vision OCR provider selected but VISION_OCR_API_KEY is not configured. "
                "Set OCR_PROVIDER=tesseract or provide VISION_OCR_API_KEY."
            )
        raise NotImplementedError(
            f"Vision LLM extraction ({self.model}) adapter hook is ready; "
            "configure your provider client before enabling OCR_PROVIDER=vision."
        )


def get_ocr_parser(provider_name: Optional[str] = None) -> OCRParser:
    """Return the configured OCRParser implementation."""
    name = (provider_name or settings.OCR_PROVIDER or "tesseract").strip().lower()
    if name == "tesseract":
        return TesseractOCRParser()
    if name == "vision":
        return VisionLLMOCRParser()
    raise ValueError(f"Unsupported OCR provider: '{name}'")
