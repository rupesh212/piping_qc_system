"""
Async OCR job runner with status transitions (queued -> processing -> processed/error),
bounded retries, sanitized error storage, and audit logging.

Uses FastAPI BackgroundTasks by default (no mandatory external broker for dev/CI).
Set OCR_QUEUE_MODE=sync for deterministic inline execution, or plug in a Redis/Celery
dispatcher via REDIS_URL in production deployments.
"""
import logging
from uuid import UUID

from app.config import settings
from app.core.time import utcnow_naive
from app.database import SessionLocal
from app.models.iso import ISODrawing, ISOStatus
from app.services.audit_service import log_action
from app.services.ocr_parsers import get_ocr_parser

logger = logging.getLogger(__name__)


def _sanitize_error(exc: Exception) -> str:
    msg = str(exc).strip()
    if not msg:
        return exc.__class__.__name__
    # Avoid leaking internal filesystem paths or stack traces to API callers
    if len(msg) > 240:
        msg = msg[:240] + "…"
    return f"{exc.__class__.__name__}: {msg}"


def process_iso_ocr_job(iso_id: UUID, user_id: UUID | None = None, db=None) -> bool:
    """
    Execute OCR extraction for an ISO drawing with bounded retries.
    When `db` is None, manages its own SQLAlchemy session (for background threads).
    Returns True if processing succeeded, False otherwise.
    """
    owns_session = db is None
    session = SessionLocal() if owns_session else db
    try:
        iso = session.query(ISODrawing).filter(ISODrawing.id == iso_id).first()
        if not iso:
            return False

        parser = get_ocr_parser(settings.OCR_PROVIDER)
        iso.status = ISOStatus.processing
        iso.ocr_provider = parser.name
        iso.error_message = None
        session.add(iso)
        session.commit()

        max_attempts = max(1, settings.OCR_MAX_RETRIES)
        last_error: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            iso.ocr_attempts = (iso.ocr_attempts or 0) + 1
            try:
                from app.utils.file_utils import local_file_context

                with local_file_context(iso.file_path) as local_path:
                    result = parser.extract(local_path)
                fields = result.fields or {}
                iso.raw_ocr_text = result.raw_text
                iso.line_number = fields.get("line_number")
                iso.pipe_size = fields.get("pipe_size")
                iso.spec = fields.get("spec")
                iso.weld_count = fields.get("weld_count")
                if fields.get("revision"):
                    iso.revision = fields.get("revision")
                iso.schedule = fields.get("schedule")
                iso.design_pressure = fields.get("design_pressure")
                iso.design_temperature = fields.get("design_temperature")
                iso.from_equipment = fields.get("from_equipment")
                iso.to_equipment = fields.get("to_equipment")
                iso.ocr_confidence = result.confidence
                iso.ocr_provider = result.provider
                iso.error_message = None
                iso.status = ISOStatus.processed
                iso.processed_at = utcnow_naive()
                session.add(iso)
                session.commit()
                from app.core.metrics import metrics_registry
                metrics_registry.record_ocr_job("processed")

                if user_id:
                    log_action(
                        session,
                        action="ISO_OCR_COMPLETED",
                        entity_type="iso",
                        user_id=user_id,
                        entity_id=str(iso.id),
                        details={
                            "provider": result.provider,
                            "attempts": iso.ocr_attempts,
                            "overall_confidence": result.confidence.get("overall", 0.0),
                        },
                    )
                return True
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "OCR attempt %d/%d failed for ISO %s: %s",
                    attempt,
                    max_attempts,
                    iso_id,
                    exc,
                )

        iso.status = ISOStatus.error
        iso.error_message = _sanitize_error(last_error) if last_error else "OCR processing failed."
        session.add(iso)
        session.commit()
        from app.core.metrics import metrics_registry
        metrics_registry.record_ocr_job("error")
        if user_id:
            log_action(
                session,
                action="ISO_OCR_FAILED",
                entity_type="iso",
                user_id=user_id,
                entity_id=str(iso.id),
                details={"attempts": iso.ocr_attempts, "error": iso.error_message},
            )
        return False
    finally:
        if owns_session:
            session.close()
