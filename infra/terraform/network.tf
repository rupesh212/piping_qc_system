# Opt-in VPC, subnets, NAT gateway(s), security groups, and Application Load Balancer.
# Enabled when var.enable_network_and_ecs_services = true.

data "aws_availability_zones" "available" {
  count = var.enable_network_and_ecs_services ? 1 : 0
  state = "available"
}

locals {
  azs = var.enable_network_and_ecs_services ? (
    length(var.availability_zones) >= 2
    ? slice(var.availability_zones, 0, 2)
    : slice(data.aws_availability_zones.available[0].names, 0, 2)
  ) : []
  nat_count   = var.enable_network_and_ecs_services ? (var.single_nat_gateway ? 1 : 2) : 0
  enable_tls  = var.enable_network_and_ecs_services && var.acm_certificate_arn != ""
  backend_eps = ["/api/*", "/health", "/live", "/ready", "/metrics"]
}

resource "aws_vpc" "main" {
  count                = var.enable_network_and_ecs_services ? 1 : 0
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "${local.name_prefix}-vpc"
  }
}

resource "aws_internet_gateway" "main" {
  count  = var.enable_network_and_ecs_services ? 1 : 0
  vpc_id = aws_vpc.main[0].id

  tags = {
    Name = "${local.name_prefix}-igw"
  }
}

resource "aws_subnet" "public" {
  count                   = var.enable_network_and_ecs_services ? 2 : 0
  vpc_id                  = aws_vpc.main[0].id
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index)
  availability_zone       = local.azs[count.index]
  map_public_ip_on_launch = true

  tags = {
    Name = "${local.name_prefix}-public-${local.azs[count.index]}"
  }
}

resource "aws_subnet" "private" {
  count             = var.enable_network_and_ecs_services ? 2 : 0
  vpc_id            = aws_vpc.main[0].id
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, count.index + 10)
  availability_zone = local.azs[count.index]

  tags = {
    Name = "${local.name_prefix}-private-${local.azs[count.index]}"
  }
}

resource "aws_eip" "nat" {
  count  = local.nat_count
  domain = "vpc"

  tags = {
    Name = "${local.name_prefix}-nat-eip-${count.index}"
  }
}

resource "aws_nat_gateway" "main" {
  count         = local.nat_count
  allocation_id = aws_eip.nat[count.index].id
  subnet_id     = aws_subnet.public[count.index].id

  depends_on = [aws_internet_gateway.main]

  tags = {
    Name = "${local.name_prefix}-nat-${count.index}"
  }
}

resource "aws_route_table" "public" {
  count  = var.enable_network_and_ecs_services ? 1 : 0
  vpc_id = aws_vpc.main[0].id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main[0].id
  }

  tags = {
    Name = "${local.name_prefix}-public-rt"
  }
}

resource "aws_route_table_association" "public" {
  count          = var.enable_network_and_ecs_services ? 2 : 0
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public[0].id
}

resource "aws_route_table" "private" {
  count  = local.nat_count
  vpc_id = aws_vpc.main[0].id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main[count.index].id
  }

  tags = {
    Name = "${local.name_prefix}-private-rt-${count.index}"
  }
}

resource "aws_route_table_association" "private" {
  count          = var.enable_network_and_ecs_services ? 2 : 0
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private[var.single_nat_gateway ? 0 : count.index].id
}

# Security Groups (least-privilege layering: ALB -> ECS -> RDS)
resource "aws_security_group" "alb" {
  count       = var.enable_network_and_ecs_services ? 1 : 0
  name        = "${local.name_prefix}-alb-sg"
  description = "Allow HTTP/HTTPS ingress to the Application Load Balancer"
  vpc_id      = aws_vpc.main[0].id

  ingress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }

  dynamic "ingress" {
    for_each = local.enable_tls ? [1] : []
    content {
      from_port   = 443
      to_port     = 443
      protocol    = "tcp"
      cidr_blocks = ["0.0.0.0/0"]
    }
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "ecs_frontend" {
  count       = var.enable_network_and_ecs_services ? 1 : 0
  name        = "${local.name_prefix}-frontend-sg"
  description = "Allow HTTP traffic from ALB to frontend Nginx tasks"
  vpc_id      = aws_vpc.main[0].id

  ingress {
    from_port       = 80
    to_port         = 80
    protocol        = "tcp"
    security_groups = [aws_security_group.alb[0].id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "ecs_backend" {
  count       = var.enable_network_and_ecs_services ? 1 : 0
  name        = "${local.name_prefix}-backend-sg"
  description = "Allow port 8000 traffic from ALB to FastAPI backend tasks"
  vpc_id      = aws_vpc.main[0].id

  ingress {
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb[0].id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_security_group" "rds" {
  count       = var.enable_network_and_ecs_services ? 1 : 0
  name        = "${local.name_prefix}-rds-sg"
  description = "Allow PostgreSQL traffic only from backend ECS tasks"
  vpc_id      = aws_vpc.main[0].id

  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.ecs_backend[0].id]
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

# Application Load Balancer & target groups
resource "aws_lb" "main" {
  count                      = var.enable_network_and_ecs_services ? 1 : 0
  name                       = "${local.name_prefix}-alb"
  internal                   = false
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.alb[0].id]
  subnets                    = aws_subnet.public[*].id
  drop_invalid_header_fields = true
}

resource "aws_lb_target_group" "frontend" {
  count       = var.enable_network_and_ecs_services ? 1 : 0
  name        = "${local.name_prefix}-fe-tg"
  port        = 80
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main[0].id

  health_check {
    path                = "/"
    matcher             = "200"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 30
    timeout             = 5
  }
}

resource "aws_lb_target_group" "backend" {
  count       = var.enable_network_and_ecs_services ? 1 : 0
  name        = "${local.name_prefix}-be-tg"
  port        = 8000
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main[0].id

  health_check {
    path                = "/ready"
    matcher             = "200"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 30
    timeout             = 5
  }
}

resource "aws_lb_listener" "http" {
  count             = var.enable_network_and_ecs_services ? 1 : 0
  load_balancer_arn = aws_lb.main[0].arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = local.enable_tls ? "redirect" : "forward"
    target_group_arn = local.enable_tls ? null : aws_lb_target_group.frontend[0].arn

    dynamic "redirect" {
      for_each = local.enable_tls ? [1] : []
      content {
        port        = "443"
        protocol    = "HTTPS"
        status_code = "HTTP_301"
      }
    }
  }
}

resource "aws_lb_listener" "https" {
  count             = local.enable_tls ? 1 : 0
  load_balancer_arn = aws_lb.main[0].arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = var.acm_certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.frontend[0].arn
  }
}

resource "aws_lb_listener_rule" "backend_http" {
  count        = var.enable_network_and_ecs_services && !local.enable_tls ? 1 : 0
  listener_arn = aws_lb_listener.http[0].arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend[0].arn
  }

  condition {
    path_pattern {
      values = local.backend_eps
    }
  }
}

resource "aws_lb_listener_rule" "backend_https" {
  count        = local.enable_tls ? 1 : 0
  listener_arn = aws_lb_listener.https[0].arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend[0].arn
  }

  condition {
    path_pattern {
      values = local.backend_eps
    }
  }
}
