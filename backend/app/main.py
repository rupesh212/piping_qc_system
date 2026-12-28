import logging
import os
import time

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1 import auth, audit_logs, dashboard, engineering, iso, line_list, pms, reports, users
from app.config import settings
from app.core.logging_config import configure_logging, request_logging_middleware
from app.core.metrics import metrics_registry
from app.database import get_db

configure_logging(settings.LOG_LEVEL)
logger = logging.getLogger(__name__)

# Optional Sentry error tracking when SENTRY_DSN is configured
if settings.SENTRY_DSN:
    try:
        import sentry_sdk

        sentry_sdk.init(dsn=settings.SENTRY_DSN, environment=settings.ENVIRONMENT)
        logger.info("Sentry SDK initialized.")
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed.")

app = FastAPI(title=settings.PROJECT_NAME, version="1.0.0")

# Build allowed origins list from env (comma-separated), defaulting to localhost
_raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
_allowed_origins = [o.strip().rstrip("/") for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.middleware("http")(request_logging_middleware)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - start
    route = request.scope.get("route")
    path_label = route.path if route is not None else request.url.path
    if path_label != "/metrics":
        metrics_registry.record_http(request.method, path_label, response.status_code, duration)
    return response


# Ensure upload directory exists
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)

app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(iso.router, prefix="/api/v1/iso", tags=["iso"])
app.include_router(engineering.router, prefix="/api/v1/iso", tags=["engineering"])
app.include_router(line_list.router, prefix="/api/v1/linelist", tags=["linelist"])
app.include_router(pms.router, prefix="/api/v1/pms", tags=["pms"])
app.include_router(dashboard.router, prefix="/api/v1/dashboard", tags=["dashboard"])
app.include_router(users.router, prefix="/api/v1/users", tags=["users"])
app.include_router(reports.router, prefix="/api/v1/reports", tags=["reports"])
app.include_router(audit_logs.router, prefix="/api/v1/audit-logs", tags=["audit-logs"])


@app.get("/health")
def health_check():
    return {"status": "ok", "service": settings.PROJECT_NAME}


@app.get("/live")
def liveness_check():
    return {"status": "alive"}


@app.get("/ready")
def readiness_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ready", "database": "ok"}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready", "database": "unreachable"},
        )


@app.get("/metrics", include_in_schema=False)
def prometheus_metrics(request: Request):
    """Expose Prometheus text metrics (requires Bearer METRICS_TOKEN when configured)."""
    if settings.METRICS_TOKEN:
        auth_header = request.headers.get("Authorization", "")
        if auth_header != f"Bearer {settings.METRICS_TOKEN}":
            raise HTTPException(status_code=401, detail="Invalid or missing metrics token")
    return PlainTextResponse(
        metrics_registry.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
