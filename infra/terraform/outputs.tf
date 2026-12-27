output "uploads_bucket_name" {
  description = "Private encrypted S3 bucket for ISO drawings and Excel uploads"
  value       = aws_s3_bucket.uploads.id
}

output "database_endpoint" {
  description = "RDS PostgreSQL endpoint (private VPC only)"
  value       = aws_db_instance.postgres.endpoint
}

output "app_secrets_arn" {
  description = "Secrets Manager ARN storing SECRET_KEY and API credentials"
  value       = aws_secretsmanager_secret.app_secrets.arn
}

output "backend_ecr_repository_url" {
  description = "ECR repository URL for the FastAPI backend image"
  value       = aws_ecr_repository.backend.repository_url
}

output "frontend_ecr_repository_url" {
  description = "ECR repository URL for the Nginx/React frontend image"
  value       = aws_ecr_repository.frontend.repository_url
}

output "ecs_cluster_name" {
  description = "ECS Fargate cluster name"
  value       = aws_ecs_cluster.main.name
}

output "ecs_cluster_arn" {
  description = "ECS Fargate cluster ARN"
  value       = aws_ecs_cluster.main.arn
}
