# Copilot Instructions — Piping QA/QC Automation System

Repository layout and working conventions for automated contributors.

## Architecture Overview

- **`backend/`** — FastAPI + SQLAlchemy 2.0 + Alembic + PostgreSQL 15 API (`app/api/v1/`, `app/core/`, `app/models/`, `app/schemas/`, `app/services/`, `app/utils/`).
  - OCR via `pytesseract` + `pdf2image` (`tesseract-ocr` and `poppler-utils` system packages).
  - Excel parsing via `pandas` + `openpyxl` (`.xlsx`) and `xlrd` (`.xls`).
  - JWT auth (`python-jose`) + bcrypt (`passlib`), with role guards `require_admin` and `require_qa_or_admin` in `app/core/deps.py`.
- **`frontend/`** — React 18 + Vite + Tailwind CSS + Recharts, served by nginx (`nginx.conf` proxies `/api/` to `http://backend:8000` using Docker DNS resolver `127.0.0.11`).
- **`mobile/`** — Flutter 3.x field companion app (`lib/services/api_service.dart`).
- **`navisworks_plugin/`** — C# Navisworks add-in syncing with `/api/v1/iso/navisworks-sync`.
- **`docker-compose.yml`** — Local/integration stack (`db`, `backend`, `frontend`, optional `pgadmin` profile `tools`).

## Key Environment Variables

Copy `.env.example` to `.env` before running locally. Notable variables:
- `DATABASE_URL` — PostgreSQL connection string (uses `postgresql://` with `psycopg2-binary`).
- `SECRET_KEY` — Required strong secret when `ENVIRONMENT=production` (startup fails if left at default).
- `CORS_ORIGINS` — Comma-separated explicit origins (never pair `*` with `allow_credentials=True`).
- `SEED_ADMIN_PASSWORD` — Required (no default) when running `backend/seed.py`.
- `VITE_API_URL` — Build-time Vite arg (default `""` for relative `/api/v1` behind nginx).

## Local Checks & CI Parity

- **Backend** (from `backend/`):
  - Syntax: `python -m py_compile $(find app -name "*.py") seed.py`
  - Migrations: `alembic upgrade head`
  - Seed: `SEED_ADMIN_PASSWORD=<pass> python seed.py`
  - Run server: `uvicorn app.main:app --host 0.0.0.0 --port 8000`
  - CI workflow: `.github/workflows/backend-ci.yml`
- **Frontend** (from `frontend/`):
  - Install & build: `npm ci && npm run build`
  - Docker smoke test: `docker build -t piping-qc-frontend ./frontend` and verify HTTP 200 on port 80
  - CI workflow: `.github/workflows/frontend-ci.yml`
- **Mobile** (from `mobile/`):
  - `flutter pub get && flutter analyze --no-pub && flutter test --no-pub`
  - CI workflow: `.github/workflows/mobile-ci.yml`
- **Integration**: `.github/workflows/integration-ci.yml` exercises `db + backend + frontend` via `docker compose` and nginx `/api/` proxy.

## Conventions & Gotchas

- **SQLAlchemy driver pin**: Keep `sqlalchemy>=2.0.0,<2.1.0` while using `psycopg2-binary`; SQLAlchemy 2.1+ defaults `postgresql://` to `psycopg` (v3).
- **Trailing slashes**: FastAPI collection routes (e.g. `/api/v1/iso/`) include a trailing slash; clients should include it to avoid 307 redirects.
- **Passwords**: Enforce `min_length=8` on both user creation (`UserCreate`) and password changes. Never log or commit plaintext passwords or tokens.
- **User deactivation**: Keep admin self-deactivation blocked in both `PATCH /api/v1/users/{id}` and `DELETE /api/v1/users/{id}`.
- **Uploads**: Validate content type, file extension, and magic bytes in `app/utils/file_utils.py`.
- **Database queries**: Avoid N+1 loops; use `JOIN` / `GROUP BY` aggregates (see `dashboard.py` and `iso.py` `navisworks_sync`), and guard `.in_(...)` calls when ID lists may be empty.
- **Validation enum**: `RuleResult` uses `values_callable` (`pass`, `fail`, `warning`); surface `warning_count` separately from `pass_count` in dashboard summaries and charts.
- **Frontend 401 handling**: Do not trigger a full-page redirect to `/login` when the 401 came from `/auth/login` or while already on `/login`.
- **Nginx proxy**: Keep dynamic DNS resolution (`resolver 127.0.0.11` + variable `proxy_pass`) in `frontend/nginx.conf` so standalone container smoke tests start without a `backend` host.
- **Audit logs**: Record significant mutations (`ISO_UPLOAD`, `ISO_VALIDATE`, `LINELIST_UPLOAD`, `PMS_UPLOAD`, `USER_UPDATED`, `USER_DEACTIVATED`) via `app/services/audit_service.py`.
