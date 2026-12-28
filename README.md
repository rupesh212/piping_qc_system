# Piping QA/QC Automation System

An enterprise-grade system for automating piping isometric (ISO) QA/QC validation against Engineering Line Lists and Piping Material Specifications (PMS) — replacing manual checking across Bluebeam, Excel, and PDF markups.

## Key Capabilities

- **Async ISO Drawing Ingestion & OCR**: Upload PDF/image isometric drawings (`queued` → `processing` → `processed` / `error`) with Pillow preprocessing, title-block cropping, bounded retries, per-field confidence scoring, pluggable OCR providers (`tesseract` default, OpenAI-compatible `vision` adapter), and full revision chaining & diffing (`supersedes_id`).
- **Line List & PMS Management**: Upload Excel (`.xlsx`/`.xls`) Line Lists and PMS matrices with batch metadata, search/pagination, safe deletion, and CSV/XLSX exports.
- **8-Rule Cross-Validation Engine**: Automated single and batch validation covering spec, size, PMS existence/material/rating/size-range, routing (`from_equipment`/`to_equipment`), and BOM-vs-PMS consistency.
- **Engineering Modules**: Per-ISO Bill of Materials (BOM) CRUD, CSV/XLSX bulk import, BOM-vs-PMS validation, Weld & NDT tracking, and SVG QR tag generation.
- **Dashboards, Anomaly Detection & Reports**: KPI summary, error feed, per-line status, heuristic anomaly risk scoring, CSV/XLSX filtered exports, multi-sheet Excel dossier, and ReportLab **PDF QA/QC dossier** (`format=pdf`).
- **Security & Observability**: JWT access tokens + rotating refresh tokens with revocation (`/auth/refresh`, `/auth/logout`), RBAC (`admin` / `qa` / `site`), audit logging, sliding-window login rate limiter (in-memory or Redis-backed), `X-Request-ID` tracing, structured JSON logs, `/health`, `/live`, `/ready`, Prometheus `/metrics` (optional Bearer token), and optional `SENTRY_DSN` hook.
- **Multi-Client Ecosystem**:
  - **Web App (`frontend/`)**: React 19, Vite 8, Tailwind CSS 4, Recharts, route-level code splitting (`React.lazy`), automatic 401 refresh rotation, accessible mobile drawer, ESLint 10, and Vitest 5.
  - **Mobile App (`mobile/`)**: Flutter companion with refresh-token rotation, logout revocation, PDF (`file_picker`) + image upload with async OCR polling, QR camera scanner (`mobile_scanner`), BOM & Weld/NDT CRUD + PMS validation, offline ISO list/detail cache, pending-edit write queue & replay, and conditional Android release signing (`key.properties`).
  - **Navisworks Plugin (`navisworks_plugin/`)**: C# `.NET Framework 4.8` plugin for Autodesk Navisworks Manage 2024 with automatic 401 token refresh and 3D model status sync (`ModelSyncService.cs`).

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.1 (`psycopg` v3), Alembic (`0001`–`0005`), PostgreSQL 15 |
| OCR & Media | `pytesseract`, `pdf2image`, `Pillow`, `qrcode` |
| Documents & Reports | `pandas`, `openpyxl`, `xlrd`, `reportlab` (PDF dossier) |
| Auth & Security | `PyJWT` (HS256 JWT), `bcrypt`, refresh-token rotation, sliding-window rate limiter |
| Storage & Optional Infra | Local disk or lazy-loaded S3 (`STORAGE_BACKEND=local\|s3`), optional Redis limiter & OCR queue (`REDIS_URL`, `OCR_QUEUE_MODE=redis`), optional Sentry (`SENTRY_DSN`) — see `backend/requirements-optional.txt` |
| Frontend | React 19, React Router, Axios, Vite 8, Tailwind CSS 4, Recharts, ESLint 10, Vitest 5 (`Node 22` CI) |
| Mobile | Flutter (Dart) with `http`, `provider`, `shared_preferences`, `file_picker`, `mobile_scanner` |
| E2E & CI/CD | Playwright (`chromium` + `mobile-chrome`), GitHub Actions (backend/frontend/mobile/integration/CD), AWS Terraform (S3/RDS/ECR/ECS/IAM) + `infra/ecs/` templates |
| Infrastructure | Docker + `docker-compose.yml` (`dev` / `prod` overlays), Nginx reverse proxy |

## Quick Start (Docker Compose)

```bash
# 1. Configure environment variables
cp .env.example .env
# Edit .env and set a strong SECRET_KEY (32+ random chars) and database credentials

# 2. Start services (default stack)
docker compose up -d --build

# Or use the development overlay (hot reload / dev mounts)
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build

# Or use the production overlay (gunicorn/uvicorn workers, hardened defaults)
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build

# 3. Run DB migrations and seed the default admin account
docker compose exec backend alembic upgrade head
docker compose exec backend python seed.py
```

### Local Service URLs
- **Web App (Nginx proxy):** `http://localhost:3000`
- **API Docs (Swagger UI):** `http://localhost:8000/docs`
- **Health / Probes / Metrics:** `/health`, `/live`, `/ready`, `/metrics`

### Default Seeded Account
| Username | Password | Role |
|---|---|---|
| `admin` | `$SEED_ADMIN_PASSWORD` (defaults to `admin123` in dev) | `admin` |

> **Security note:** Always override `SECRET_KEY`, `POSTGRES_PASSWORD`, and `SEED_ADMIN_PASSWORD` in production.

## Environment Variables

See [`.env.example`](.env.example) for the complete template:

| Variable | Default / Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection URI |
| `SECRET_KEY` | JWT signing secret (required strong value in production) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime (default `480`) |
| `UPLOAD_DIR` / `MAX_UPLOAD_SIZE_MB` | Local upload directory and size cap |
| `OCR_PROVIDER` / `OCR_QUEUE_MODE` / `OCR_MAX_RETRIES` | `tesseract` (or `vision`), `background`/`sync`, retry bound |
| `VISION_OCR_API_KEY` / `VISION_OCR_BASE_URL` / `VISION_OCR_MODEL` / `VISION_OCR_TIMEOUT_SECONDS` | OpenAI-compatible Vision LLM OCR settings (OpenAI, Gemini, Ollama, vLLM) |
| `REDIS_URL` | Optional Redis URL enabling multi-worker login rate limiting |
| `METRICS_TOKEN` | Optional Bearer token protecting `GET /metrics` |
| `SENTRY_DSN` | Optional Sentry DSN (requires `sentry-sdk` installed) |
| `STORAGE_BACKEND` / `S3_BUCKET` / `S3_REGION` | `local` (default) or `s3` (lazy-imports `boto3`) |

## Validation Rules (8 Rules)

| # | Rule | Logic |
|---|---|---|
| 1 | `spec_match` | ISO spec matches Line List spec |
| 2 | `size_match` | ISO pipe size matches Line List pipe size |
| 3 | `pms_spec_exists` | Spec code exists in PMS |
| 4 | `pms_material_valid` | PMS material is non-empty |
| 5 | `pms_rating_check` | PMS pressure rating is non-empty |
| 6 | `pms_size_range_check` | ISO pipe size falls within PMS `size_range` |
| 7 | `routing_match` | ISO `from_equipment` / `to_equipment` match Line List |
| 8 | `bom_pms_consistency` | Every ISO BOM entry is compatible with the PMS matrix |

## API Endpoints Overview

### Auth & Users
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/auth/login` | Login → `access_token` + `refresh_token` |
| `POST` | `/api/v1/auth/refresh` | Rotate refresh token → new token pair |
| `POST` | `/api/v1/auth/logout` | Revoke refresh token |
| `POST` | `/api/v1/auth/register` | Create user (`admin` only) |
| `GET` | `/api/v1/auth/me` | Current user profile |
| `GET` / `PATCH` / `DELETE` | `/api/v1/users/{id}` | List, update role/status, deactivate users (`admin` only) |

### ISO Drawings, Revisions & Async OCR
| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/iso/upload` | Upload ISO drawing (supports optional `project_name`, `revision`, `supersedes_id`) |
| `GET` | `/api/v1/iso/` | Paginated/filtered ISO list |
| `GET` / `PATCH` / `DELETE` | `/api/v1/iso/{id}` | Fetch, edit metadata/supersedes link, or delete ISO |
| `GET` | `/api/v1/iso/{id}/status` | Poll async OCR processing status & confidence |
| `POST` | `/api/v1/iso/{id}/reprocess` | Re-run OCR extraction |
| `POST` | `/api/v1/iso/{id}/validate` | Run all 8 validation rules |
| `POST` | `/api/v1/iso/validate-batch` | Batch-validate multiple ISOs |
| `GET` | `/api/v1/iso/{id}/results` | Retrieve persisted validation results |
| `GET` | `/api/v1/iso/{id}/revisions` | Revision chain for a drawing |
| `GET` | `/api/v1/iso/{id}/diff/{other_id}` | Field-level diff between two revisions |

### Engineering (BOM, Welds & QR)
| Method | Path | Description |
|---|---|---|
| `GET` / `POST` | `/api/v1/iso/{id}/bom` | List / create BOM entries |
| `POST` | `/api/v1/iso/{id}/bom/import` | Bulk import BOM entries from `.csv` / `.xlsx` / `.xls` |
| `POST` | `/api/v1/iso/{id}/bom/validate` | Validate BOM entries against PMS |
| `PATCH` / `DELETE` | `/api/v1/iso/{id}/bom/{entry_id}` | Update or remove a BOM entry |
| `GET` / `POST` | `/api/v1/iso/{id}/welds` | List / create weld & NDT records |
| `PATCH` / `DELETE` | `/api/v1/iso/{id}/welds/{weld_id}` | Update or remove a weld record |
| `GET` | `/api/v1/iso/{id}/qr` | Download SVG QR code tag for the ISO |

### Line List, PMS, Dashboard, Reports & Audit Logs
| Method | Path | Description |
|---|---|---|
| `POST` / `GET` / `DELETE` | `/api/v1/linelist/...` | Upload, list batches, search entries, delete batch |
| `POST` / `GET` / `DELETE` | `/api/v1/pms/...` | Upload, list batches, search entries, delete batch |
| `GET` | `/api/v1/dashboard/summary` | KPI totals and pass rate |
| `GET` | `/api/v1/dashboard/errors` | Recent validation failures |
| `GET` | `/api/v1/dashboard/line-status` | Per-line validation status & error counts |
| `GET` | `/api/v1/dashboard/anomaly-report` | Heuristic anomaly & risk scoring report |
| `GET` | `/api/v1/reports/validation-summary` | Filtered export (`format=csv` or `format=xlsx`) |
| `GET` | `/api/v1/reports/qc-report` | Multi-sheet Excel dossier (`format=xlsx`) or ReportLab PDF (`format=pdf`) |
| `GET` | `/api/v1/reports/pms-export/{batch_id}` | Export PMS batch CSV |
| `GET` | `/api/v1/audit-logs/` | Paginated, filterable audit trail (`admin` only) |
| `GET` | `/health`, `/live`, `/ready`, `/metrics` | Probes and Prometheus metrics |

## Testing & Verification

```bash
# Backend (requires PostgreSQL & requirements-dev.txt)
cd backend
alembic upgrade head
pytest -q --cov=app --cov-report=term-missing

# Frontend lint, unit/component tests & production build
cd frontend
npm ci
npm run lint
npm test
npm run build

# End-to-End Playwright tests (against running Docker Compose stack on :3000)
cd e2e
npm install
npx playwright install chromium
npm run test:e2e

# Flutter mobile checks
cd mobile
flutter analyze
flutter test
```

### Testing Directly from GitHub
- **Manual CI runs:** Open the **Actions** tab → select **Integration CI**, **Backend CI**, **Frontend CI**, or **Mobile CI** → click **Run workflow**.
- **Playwright HTML report:** Download the `playwright-report` artifact from any **Integration CI** run (retained 7 days, includes failure screenshots/traces).
- **Android APK:** Download the `debug-apk` artifact from any green **Mobile CI** run to install on an Android device or emulator.
- **Interactive web UI (Codespaces):** Click **Code → Codespaces → Create codespace on main**. The [`.devcontainer/`](.devcontainer/devcontainer.json) bootstrap automatically starts Docker Compose, runs migrations, seeds `admin` / `admin123`, and forwards ports `3000` (Web App) and `8000` (Swagger `/docs`).

### Free Live Hosting (Neon + Render)
Deploy a permanent free, no-credit-card live URL using the root [`render.yaml`](render.yaml) Blueprint paired with [Neon](https://neon.com/pricing) free PostgreSQL:
1. Create a free PostgreSQL database on **Neon** (recommended region: Singapore `ap-southeast-1`) and copy the **direct** connection string (`postgresql://...?sslmode=require`).
2. On **Render**, click **New → Blueprint** → connect this repository (select `main`).
3. Fill the prompted env vars:
   - `piping-qc-api`: paste Neon `DATABASE_URL`, choose a strong `SEED_ADMIN_PASSWORD` (used once by idempotent `seed.py`), and set `CORS_ORIGINS` to your `piping-qc-web` URL (e.g. `https://piping-qc-web.onrender.com`).
   - `piping-qc-web`: set `VITE_API_URL` to your `piping-qc-api` URL (e.g. `https://piping-qc-api.onrender.com`) and trigger a redeploy if the API URL wasn't known during the first build.
4. *(Note: Render free web services sleep when idle and use ephemeral local disk; configure `STORAGE_BACKEND=s3` for persistent file uploads.)*

## Operations, CI/CD & Infrastructure

- **Database Backups:** `scripts/backup.sh` performs timestamped `pg_dump` backups with retention cleanup.
- **Terraform (`infra/terraform/`):** Provisions private encrypted S3 uploads bucket, RDS PostgreSQL 15, Secrets Manager entry, ECR repositories (`keep_last_10` lifecycle), ECS Fargate cluster (Container Insights), and 30-day CloudWatch log groups. See [`infra/terraform/README.md`](infra/terraform/README.md).
- **CI Workflows (`.github/workflows/`):**
  - `backend-ci.yml`: Python syntax check, Alembic migrations, seed, `pytest --cov`, advisory `pip-audit`, live API smoke tests, and Docker build.
  - `frontend-ci.yml`: ESLint, advisory `npm audit --audit-level=high`, Vitest, Vite production build, and Nginx Docker smoke test.
  - `mobile-ci.yml`: `flutter analyze`, unit tests, and Android build check.
  - `integration-ci.yml`: Full Docker Compose stack spin-up, nginx proxy API tests, and Playwright E2E (`chromium` + `mobile-chrome`).
  - `cd.yml`: Publishes images to GHCR and deploys to AWS ECS Fargate via OIDC (with optional ECR mirroring, pre-cutover `alembic upgrade head` task, and `/ready` check).

## Project Structure

```text
piping_qc_system/
├── backend/                  # FastAPI app, Alembic (0001-0005), pytest suite, requirements-optional.txt
│   ├── app/api/v1/           # auth, users, iso, engineering, line_list, pms, dashboard, reports, audit_logs
│   ├── app/core/             # security, deps, logging, metrics, rate_limit, time
│   ├── app/models/           # SQLAlchemy ORM models
│   ├── app/schemas/          # Pydantic v2 schemas
│   ├── app/services/         # ocr_service, ocr_parsers, ocr_worker, rule_engine, excel_service, pdf_service, qr_service, storage, ai_service, audit_service
│   └── tests/                # test_unit.py, test_api.py
├── frontend/                 # React 19 + Vite 8 + Tailwind v4 + ESLint 10 + Vitest 5
├── mobile/                   # Flutter app (PDF/QR/BOM/Welds + offline sync) + RELEASE_CHECKLIST.md
├── navisworks_plugin/        # Autodesk Navisworks Manage 2024 C# plugin
├── e2e/                      # Playwright smoke tests
├── infra/
│   ├── ecs/                  # Fargate task-definition templates (backend/frontend)
│   └── terraform/            # AWS Terraform (S3, RDS, Secrets Manager, ECR, ECS, IAM/OIDC)
├── scripts/backup.sh         # PostgreSQL backup utility
├── docker-compose.yml        # Base stack (+ .dev.yml and .prod.yml overlays)
└── .github/workflows/        # CI/CD workflows
```
