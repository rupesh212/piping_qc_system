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
  description = "Private subnet IDs for RDS subnet group (required when enable_network_and_ecs_services is false)"
  type        = list(string)
  default     = []
}

variable "vpc_security_group_ids" {
  description = "Security group IDs allowing port 5432 from application containers only (required when enable_network_and_ecs_services is false)"
  type        = list(string)
  default     = []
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

variable "enable_network_and_ecs_services" {
  description = "Opt-in flag to provision VPC, subnets, NAT gateway, ALB, security groups, and ECS Fargate task definitions/services"
  type        = bool
  default     = false
}

variable "vpc_cidr" {
  description = "CIDR block for the managed VPC when enable_network_and_ecs_services is true"
  type        = string
  default     = "10.0.0.0/16"
}

variable "availability_zones" {
  description = "Optional explicit list of 2 availability zones; defaults to the first 2 available AZs in the region"
  type        = list(string)
  default     = []
}

variable "single_nat_gateway" {
  description = "Use a single NAT gateway to lower staging costs (set false for multi-AZ HA in production)"
  type        = bool
  default     = true
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN to enable HTTPS (443) and HTTP->HTTPS redirect on the ALB"
  type        = string
  default     = ""
}

variable "backend_desired_count" {
  description = "Initial desired task count for the backend ECS service"
  type        = number
  default     = 1
}

variable "frontend_desired_count" {
  description = "Initial desired task count for the frontend ECS service"
  type        = number
  default     = 1
}

variable "backend_cpu" {
  description = "Fargate CPU units for the backend task"
  type        = number
  default     = 512
}

variable "backend_memory" {
  description = "Fargate memory (MiB) for the backend task"
  type        = number
  default     = 1024
}

variable "frontend_cpu" {
  description = "Fargate CPU units for the frontend task"
  type        = number
  default     = 256
}

variable "frontend_memory" {
  description = "Fargate memory (MiB) for the frontend task"
  type        = number
  default     = 512
}

variable "backend_image_tag" {
  description = "Initial ECR image tag for the backend task definition"
  type        = string
  default     = "latest"
}

variable "frontend_image_tag" {
  description = "Initial ECR image tag for the frontend task definition"
  type        = string
  default     = "latest"
}
