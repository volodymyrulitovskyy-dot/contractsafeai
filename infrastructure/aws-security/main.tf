terraform {
  required_version = ">= 1.6.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.70.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# WAF for CloudFront must be managed in us-east-1.
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"
}

locals {
  name_prefix = "${var.project_name}-${var.environment}"
  common_tags = merge(
    {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "terraform"
      Compliance  = "soc2-iso27001"
    },
    var.tags
  )
}

resource "aws_kms_key" "contract_data" {
  description             = "KMS key for contract.AI data encryption (${var.environment})"
  deletion_window_in_days = 30
  enable_key_rotation     = true
  tags                    = local.common_tags
}

resource "aws_kms_alias" "contract_data" {
  name          = "alias/${local.name_prefix}-contract-data"
  target_key_id = aws_kms_key.contract_data.key_id
}

resource "aws_cloudwatch_log_group" "api" {
  name              = "/contract-ai/${var.environment}/api"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.contract_data.arn
  tags              = local.common_tags
}

resource "aws_cloudwatch_log_group" "waf" {
  provider          = aws.us_east_1
  name              = "/contract-ai/${var.environment}/waf"
  retention_in_days = var.log_retention_days
  kms_key_id        = aws_kms_key.contract_data.arn
  tags              = local.common_tags
}

resource "aws_s3_bucket" "siem_archive" {
  bucket        = var.siem_archive_bucket_name != "" ? var.siem_archive_bucket_name : "${local.name_prefix}-siem-archive"
  force_destroy = false
  tags          = local.common_tags
}

resource "aws_s3_bucket_public_access_block" "siem_archive" {
  bucket                  = aws_s3_bucket.siem_archive.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_versioning" "siem_archive" {
  bucket = aws_s3_bucket.siem_archive.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "siem_archive" {
  bucket = aws_s3_bucket.siem_archive.id

  rule {
    apply_server_side_encryption_by_default {
      kms_master_key_id = aws_kms_key.contract_data.arn
      sse_algorithm     = "aws:kms"
    }
    bucket_key_enabled = true
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "siem_archive" {
  bucket = aws_s3_bucket.siem_archive.id

  rule {
    id     = "siem-retention"
    status = "Enabled"

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    transition {
      days          = 90
      storage_class = "GLACIER"
    }

    expiration {
      days = var.siem_archive_retention_days
    }

    noncurrent_version_expiration {
      noncurrent_days = var.siem_archive_retention_days
    }
  }
}

resource "aws_wafv2_web_acl" "portal" {
  provider    = aws.us_east_1
  name        = "${local.name_prefix}-portal-waf"
  description = "Managed WAF controls for contract.AI portal"
  scope       = "CLOUDFRONT"

  default_action {
    allow {}
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${local.name_prefix}-portal-waf"
    sampled_requests_enabled   = true
  }

  rule {
    name     = "AWSManagedRulesCommonRuleSet"
    priority = 0

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "managed-common"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "AWSManagedRulesKnownBadInputsRuleSet"
    priority = 1

    override_action {
      none {}
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesKnownBadInputsRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "managed-bad-inputs"
      sampled_requests_enabled   = true
    }
  }

  rule {
    name     = "RateLimitPerIp"
    priority = 2

    action {
      block {}
    }

    statement {
      rate_based_statement {
        limit              = var.waf_rate_limit_per_5m
        aggregate_key_type = "IP"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rate-limit"
      sampled_requests_enabled   = true
    }
  }

  tags = local.common_tags
}

resource "aws_wafv2_web_acl_logging_configuration" "portal" {
  provider                = aws.us_east_1
  resource_arn            = aws_wafv2_web_acl.portal.arn
  log_destination_configs = [aws_cloudwatch_log_group.waf.arn]
}

resource "aws_wafv2_web_acl_association" "portal_distribution" {
  provider     = aws.us_east_1
  count        = var.cloudfront_distribution_arn != "" ? 1 : 0
  resource_arn = var.cloudfront_distribution_arn
  web_acl_arn  = aws_wafv2_web_acl.portal.arn
}

resource "aws_iam_role" "backup_service_role" {
  name = "${local.name_prefix}-backup-service-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Principal = {
          Service = "backup.amazonaws.com"
        }
        Action = "sts:AssumeRole"
      }
    ]
  })
  tags = local.common_tags
}

resource "aws_iam_role_policy_attachment" "backup_policy_backup" {
  role       = aws_iam_role.backup_service_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForBackup"
}

resource "aws_iam_role_policy_attachment" "backup_policy_restore" {
  role       = aws_iam_role.backup_service_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSBackupServiceRolePolicyForRestores"
}

resource "aws_backup_vault" "primary" {
  name        = "${local.name_prefix}-backup-vault"
  kms_key_arn = aws_kms_key.contract_data.arn
  tags        = local.common_tags
}

resource "aws_backup_plan" "daily" {
  name = "${local.name_prefix}-daily-backup"

  rule {
    rule_name         = "daily"
    target_vault_name = aws_backup_vault.primary.name
    schedule          = var.backup_cron_schedule

    lifecycle {
      delete_after = var.backup_retention_days
    }
  }

  tags = local.common_tags
}

resource "aws_backup_selection" "protected_resources" {
  count        = length(var.protected_resource_arns) > 0 ? 1 : 0
  iam_role_arn = aws_iam_role.backup_service_role.arn
  name         = "${local.name_prefix}-backup-selection"
  plan_id      = aws_backup_plan.daily.id
  resources    = var.protected_resource_arns
}

resource "aws_guardduty_detector" "this" {
  enable = true
  tags   = local.common_tags
}

resource "aws_securityhub_account" "this" {}

resource "aws_securityhub_standards_subscription" "aws_foundational" {
  standards_arn = "arn:aws:securityhub:${var.aws_region}::standards/aws-foundational-security-best-practices/v/1.0.0"
}

resource "aws_cloudwatch_log_subscription_filter" "api_to_siem" {
  count           = var.siem_destination_arn != "" ? 1 : 0
  name            = "${local.name_prefix}-api-to-siem"
  log_group_name  = aws_cloudwatch_log_group.api.name
  filter_pattern  = ""
  destination_arn = var.siem_destination_arn
  role_arn        = var.siem_subscription_role_arn != "" ? var.siem_subscription_role_arn : null
}
