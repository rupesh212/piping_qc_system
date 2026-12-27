#!/usr/bin/env bash
# Backup PostgreSQL database and uploaded ISO/Excel files.
# Usage: ./scripts/backup.sh [backup_dir]
set -euo pipefail

BACKUP_DIR="${1:-./backups}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$BACKUP_DIR"

echo "Backing up PostgreSQL..."
docker compose exec -T db pg_dump -U "${POSTGRES_USER:-piping_user}" "${POSTGRES_DB:-piping_qc}" \
  | gzip > "${BACKUP_DIR}/db_${TIMESTAMP}.sql.gz"

echo "Backing up uploads volume..."
docker compose exec -T backend tar -czf - -C /app uploads > "${BACKUP_DIR}/uploads_${TIMESTAMP}.tar.gz"

echo "Backup complete:"
ls -lh "${BACKUP_DIR}/db_${TIMESTAMP}.sql.gz" "${BACKUP_DIR}/uploads_${TIMESTAMP}.tar.gz"
