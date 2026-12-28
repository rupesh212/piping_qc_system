#!/usr/bin/env bash
set -euo pipefail

# Bootstrap a local .env with a generated SECRET_KEY for Codespaces testing.
if [ ! -f .env ]; then
  cp .env.example .env
  RAND_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  sed -i "s|SECRET_KEY=.*|SECRET_KEY=${RAND_KEY}|" .env
  sed -i "s|POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=piping_dev_pass|" .env
  sed -i "s|DATABASE_URL=.*|DATABASE_URL=postgresql://piping_user:piping_dev_pass@db:5432/piping_qc|" .env
  sed -i "s|SEED_ADMIN_PASSWORD=.*|SEED_ADMIN_PASSWORD=admin123|" .env
fi

echo "Building and starting Docker Compose stack..."
docker compose up -d --build

echo "Waiting for database readiness..."
for i in $(seq 1 30); do
  if docker compose exec -T db pg_isready -U piping_user -d piping_qc >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

echo "Running Alembic migrations and seeding default admin (admin / admin123)..."
docker compose exec -T backend alembic upgrade head
docker compose exec -T backend python seed.py

echo "Ready! Open port 3000 for the Web App or port 8000/docs for Swagger UI."
