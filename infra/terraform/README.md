# Cloud Infrastructure & CD Guide (Phase 5)

Starter Terraform configuration for deploying **Piping QA/QC System** with:
- Private, encrypted, versioned **S3 bucket** (`uploads_bucket_name`) for ISO PDFs/images and spreadsheets (replacing local `uploads_data`).
- Managed **PostgreSQL 15** (`RDS`) with automated 7-day backups, encryption at rest, and private-only access.
- **AWS Secrets Manager** entry for `SECRET_KEY` and optional `VISION_OCR_API_KEY`.

## Usage
```bash
cd infra/terraform
terraform init
terraform plan \
  -var="environment=staging" \
  -var='subnet_ids=["subnet-aaa","subnet-bbb"]' \
  -var='vpc_security_group_ids=["sg-ccc"]'
```
Supply `TF_VAR_db_password` via environment variable or CI secret store (never commit secrets).

## Release & Migration Flow (`.github/workflows/cd.yml`)
1. Push a release tag (`git tag v1.0.0 && git push --tags`) or dispatch `cd.yml` manually.
2. Backend and frontend images are built and pushed to GHCR (`ghcr.io/<owner>/piping_qc_system-{backend,frontend}`).
3. Before shifting container traffic in staging/production, run:
   ```bash
   alembic upgrade head
   ```
4. Verify `/live` and `/ready` probes return HTTP 200.
5. Roll back by redeploying the previous `sha-*` or version tag image from GHCR.
