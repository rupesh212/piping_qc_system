import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.core.logging_config import configure_logging, request_logging_middleware
from app.database import get_db
from app.api.v1 import auth, audit_logs, engineering, iso, line_list, pms, dashboard, users, reports

configure_logging(settings.LOG_LEVEL)

app = FastAPI(title=settings.PROJECT_NAME, version="1.0.0")

# Build allowed origins list from env (comma-separated), defaulting to localhost
_raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
_allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.middleware("http")(request_logging_middleware)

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
