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
