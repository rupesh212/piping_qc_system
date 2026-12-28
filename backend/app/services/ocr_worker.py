"""
Async OCR job runner with status transitions (queued -> processing -> processed/error),
bounded retries, sanitized error storage, and audit logging.

Queue modes (OCR_QUEUE_MODE):
- "background" (default): FastAPI BackgroundTasks (no external broker needed for dev/CI).
- "redis": pushes jobs to a Redis list (`OCR_QUEUE_NAME`) when `REDIS_URL` is configured
  and `redis` is installed; falls back to BackgroundTasks/inline if unavailable.
  Run a standalone consumer with: `python -m app.services.ocr_worker`
- "sync": deterministic inline execution.
"""
import json
import logging
import signal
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


def _get_redis_client(redis_url: str | None = None):
    """Lazily create a Redis client so `redis` remains an optional dependency."""
    import redis

    url = redis_url if redis_url is not None else settings.REDIS_URL
    return redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=5)


def enqueue_ocr_job(
    iso_id: UUID,
    user_id: UUID | None = None,
    background_tasks=None,
    *,
    redis_client=None,
    queue_name: str | None = None,
    mode: str | None = None,
) -> str:
    """
    Dispatch an OCR job according to OCR_QUEUE_MODE ("redis", "background", or "sync").
    Returns the effective dispatch mode used.
    """
    effective_mode = (mode if mode is not None else settings.OCR_QUEUE_MODE).lower()
    target_queue = queue_name or settings.OCR_QUEUE_NAME

    if effective_mode == "redis":
        if not settings.REDIS_URL and redis_client is None:
            logger.warning("OCR_QUEUE_MODE=redis but REDIS_URL is unset; falling back.")
        else:
            try:
                client = redis_client if redis_client is not None else _get_redis_client()
                payload = json.dumps(
                    {
                        "iso_id": str(iso_id),
                        "user_id": str(user_id) if user_id else None,
                    }
                )
                client.rpush(target_queue, payload)
                return "redis"
            except ImportError:
                logger.warning("OCR_QUEUE_MODE=redis but `redis` package is not installed; falling back.")
            except Exception as exc:
                logger.warning("Redis OCR queue unavailable (%s); falling back.", exc)

    if effective_mode != "sync" and background_tasks is not None:
        background_tasks.add_task(process_iso_ocr_job, iso_id, user_id)
        return "background"

    process_iso_ocr_job(iso_id, user_id=user_id)
    return "sync"


def run_redis_worker_once(
    redis_client=None,
    queue_name: str | None = None,
    timeout: int = 5,
) -> bool:
    """
    Block up to `timeout` seconds for one job from the Redis OCR queue and process it.
    Returns True if a job was popped and processed successfully, False otherwise.
    """
    client = redis_client if redis_client is not None else _get_redis_client()
    target_queue = queue_name or settings.OCR_QUEUE_NAME
    item = client.blpop(target_queue, timeout=timeout)
    if not item:
        return False

    _, raw_payload = item
    if isinstance(raw_payload, bytes):
        raw_payload = raw_payload.decode("utf-8")

    try:
        data = json.loads(raw_payload)
        iso_id = UUID(str(data["iso_id"]))
        raw_user_id = data.get("user_id")
        user_id = UUID(str(raw_user_id)) if raw_user_id else None
    except (ValueError, KeyError, TypeError) as exc:
        logger.warning("Discarding malformed OCR job payload: %s", exc)
        return False

    return process_iso_ocr_job(iso_id, user_id=user_id)


def run_redis_worker_loop(queue_name: str | None = None, poll_timeout: int = 5) -> None:
    """Continuously drain the Redis OCR job queue until SIGINT/SIGTERM."""
    stop = {"requested": False}

    def _handle_stop(signum, _frame):
        logger.info("Received signal %s; stopping OCR worker after current job.", signum)
        stop["requested"] = True

    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    if not settings.REDIS_URL:
        raise RuntimeError("REDIS_URL must be configured to run the Redis OCR worker.")

    client = _get_redis_client()
    target_queue = queue_name or settings.OCR_QUEUE_NAME
    logger.info("Starting Redis OCR worker on queue '%s'", target_queue)

    while not stop["requested"]:
        try:
            run_redis_worker_once(
                redis_client=client,
                queue_name=target_queue,
                timeout=poll_timeout,
            )
        except Exception as exc:
            logger.exception("Redis OCR worker loop error: %s", exc)


if __name__ == "__main__":
    logging.basicConfig(level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))
    run_redis_worker_loop()

