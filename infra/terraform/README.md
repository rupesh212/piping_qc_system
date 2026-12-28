# Cloud Infrastructure & AWS ECS CD Guide

Terraform starter configuration for deploying **Piping QA/QC System** on AWS with:
- Private, encrypted, versioned **S3 bucket** (`uploads_bucket_name`) for ISO PDFs/images and spreadsheets (`STORAGE_BACKEND=s3`).
- Managed **PostgreSQL 15** (`RDS`) with automated 7-day backups, encryption at rest, and private-only access.
- **AWS Secrets Manager** entry for `SECRET_KEY` and optional `VISION_OCR_API_KEY`.
- Private, scan-on-push **ECR repositories** (`backend_ecr_repository_url`, `frontend_ecr_repository_url`) keeping the last 10 images.
- **ECS Fargate cluster** (`ecs_cluster_name`) with Container Insights and 30-day CloudWatch log groups.
- **IAM & Optional GitHub OIDC (`iam.tf`)**: ECS execution role (`ecs_execution_role_arn`), scoped S3 task role (`ecs_task_role_arn`), and optional GitHub Actions OIDC deploy role (`github_deploy_role_arn`, enabled when `var.github_repo` is set).
- **Opt-In Network & ALB (`network.tf`)**: Enabled via `enable_network_and_ecs_services=true`. Provisions a VPC with 2 public + 2 private subnets, NAT gateway (`single_nat_gateway` toggle), least-privilege security groups (ALB → ECS → RDS), Application Load Balancer with path routing (`/api/*`, `/health`, `/live`, `/ready`, `/metrics` → backend, `/` → frontend), and optional TLS/HTTP→HTTPS redirect (`acm_certificate_arn`).
- **Opt-In ECS Fargate Services (`ecs.tf`)**: Enabled via `enable_network_and_ecs_services=true`. Creates backend and frontend task definitions + services with deployment circuit breaker rollback and `ignore_changes = [task_definition, desired_count]` so CD rollouts stay drift-free.
- **Task Definition Templates (`../ecs/`)**: Ready-to-customize `backend-task-def.json` and `frontend-task-def.json` matching `.github/workflows/cd.yml`.

## Provisioning with Terraform

### Option A: Existing VPC / Subnets (default)
```bash
cd infra/terraform
terraform init
terraform plan \
  -var="environment=staging" \
  -var='subnet_ids=["subnet-aaa","subnet-bbb"]' \
  -var='vpc_security_group_ids=["sg-ccc"]' \
  -var="github_repo=rupesh212/piping_qc_system"
```

### Option B: Full-Stack Managed VPC + ALB + ECS Services (opt-in)
```bash
cd infra/terraform
terraform init
terraform plan \
  -var="environment=staging" \
  -var="enable_network_and_ecs_services=true" \
  -var="single_nat_gateway=true" \
  -var="github_repo=rupesh212/piping_qc_system"
```
Set `single_nat_gateway=false` and supply `acm_certificate_arn` for multi-AZ HA and HTTPS in production. Supply `TF_VAR_db_password` via environment variable or CI secret store (never commit secrets).

## Automated CD Configuration (`.github/workflows/cd.yml`)
Configure the following in each GitHub Environment (`staging` / `production`). If `AWS_DEPLOY_ROLE_ARN` or `ECS_CLUSTER` is omitted, the deploy job safely skips after pushing images to GHCR.

| Type | Name | Description |
|---|---|---|
| Secret | `AWS_DEPLOY_ROLE_ARN` | IAM Role ARN assumed via GitHub OIDC (`id-token: write`) |
| Variable | `AWS_REGION` | AWS region (default `us-east-1`) |
| Variable | `ECS_CLUSTER` | Target ECS cluster name (`ecs_cluster_name` output) |
| Variable | `ECS_BACKEND_SERVICE` | ECS service name for FastAPI backend |
| Variable | `ECS_FRONTEND_SERVICE` | ECS service name for Nginx/React frontend |
| Variable | `ECS_BACKEND_TASK_DEF` | ECS task definition family/ARN for backend |
| Variable | `ECS_FRONTEND_TASK_DEF` | ECS task definition family/ARN for frontend |
| Variable | `ECS_BACKEND_CONTAINER` | Container name inside backend task def (default `backend`) |
| Variable | `ECS_FRONTEND_CONTAINER` | Container name inside frontend task def (default `frontend`) |
| Variable | `ECR_BACKEND_REPO` | *(Optional)* Mirror GHCR image to this ECR repo URI |
| Variable | `ECR_FRONTEND_REPO` | *(Optional)* Mirror GHCR image to this ECR repo URI |
| Variable | `ECS_SUBNET_IDS` | *(Optional)* Comma-separated private subnets for pre-cutover `alembic upgrade head` Fargate task |
| Variable | `ECS_SECURITY_GROUP_ID` | *(Optional)* Security group ID for migration task |
| Variable | `DEPLOY_HEALTHCHECK_URL` | *(Optional)* Public/internal `/ready` URL checked after rollout |

## Release Flow
1. Push a release tag (`git tag v1.0.0 && git push --tags`) or manually dispatch `cd.yml`.
2. Backend and frontend images are built and pushed to GHCR (`sha-<commit>` and tag refs).
3. When AWS OIDC secrets/vars are set, `deploy-aws-ecs` optionally mirrors images to ECR, runs `alembic upgrade head` as a one-off Fargate task, rolls out backend then frontend services with stability checks, and verifies `/ready`.
4. Roll back by redeploying the previous `sha-*` or version tag image.
