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

output "ecs_execution_role_arn" {
  description = "IAM execution role ARN for ECS tasks"
  value       = aws_iam_role.ecs_execution.arn
}

output "ecs_task_role_arn" {
  description = "IAM runtime role ARN for ECS tasks (S3 access)"
  value       = aws_iam_role.ecs_task.arn
}

output "github_deploy_role_arn" {
  description = "GitHub Actions OIDC deploy role ARN (null when github_repo is unset)"
  value       = var.github_repo != "" ? aws_iam_role.github_deploy[0].arn : null
}

output "vpc_id" {
  description = "Managed VPC ID (null when enable_network_and_ecs_services is false)"
  value       = var.enable_network_and_ecs_services ? aws_vpc.main[0].id : null
}

output "private_subnet_ids" {
  description = "Private subnet IDs for ECS services and migration tasks"
  value       = var.enable_network_and_ecs_services ? aws_subnet.private[*].id : []
}

output "backend_security_group_id" {
  description = "Security group ID for backend ECS tasks and migrations"
  value       = var.enable_network_and_ecs_services ? aws_security_group.ecs_backend[0].id : null
}

output "alb_dns_name" {
  description = "Public DNS name of the Application Load Balancer"
  value       = var.enable_network_and_ecs_services ? aws_lb.main[0].dns_name : null
}

output "backend_service_name" {
  description = "Backend ECS service name"
  value       = var.enable_network_and_ecs_services ? aws_ecs_service.backend[0].name : null
}

output "frontend_service_name" {
  description = "Frontend ECS service name"
  value       = var.enable_network_and_ecs_services ? aws_ecs_service.frontend[0].name : null
}

output "backend_task_definition_family" {
  description = "Backend ECS task definition family"
  value       = var.enable_network_and_ecs_services ? aws_ecs_task_definition.backend[0].family : null
}

output "frontend_task_definition_family" {
  description = "Frontend ECS task definition family"
  value       = var.enable_network_and_ecs_services ? aws_ecs_task_definition.frontend[0].family : null
}
