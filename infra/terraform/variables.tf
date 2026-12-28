variable "project_name" {
  description = "Short project slug used to name cloud resources"
  type        = string
  default     = "piping-qc"
}

variable "environment" {
  description = "Deployment environment (staging or production)"
  type        = string
  default     = "staging"
}

variable "aws_region" {
  description = "Target AWS region"
  type        = string
  default     = "us-east-1"
}

variable "db_instance_class" {
  description = "RDS PostgreSQL instance size"
  type        = string
  default     = "db.t4g.micro"
}

variable "db_username" {
  description = "Master username for managed PostgreSQL"
  type        = string
  default     = "piping_user"
}

variable "db_password" {
  description = "Master password for managed PostgreSQL (supply via TF_VAR_db_password or Secrets Manager)"
  type        = string
  sensitive   = true
}

variable "subnet_ids" {
  description = "Private subnet IDs for RDS subnet group"
  type        = list(string)
}

variable "vpc_security_group_ids" {
  description = "Security group IDs allowing port 5432 from application containers only"
  type        = list(string)
}

variable "github_repo" {
  description = "Optional owner/repo slug (e.g. rupesh212/piping_qc_system) to create the GitHub OIDC deploy role"
  type        = string
  default     = ""
}

variable "create_github_oidc_provider" {
  description = "Set false if your AWS account already has an OIDC provider for token.actions.githubusercontent.com"
  type        = bool
  default     = true
}
