variable "project_name" {
  description = "Project slug used in resource names."
  type        = string
  default     = "contract-ai"
}

variable "environment" {
  description = "Deployment environment."
  type        = string
  default     = "production"
}

variable "aws_region" {
  description = "AWS region for regional resources."
  type        = string
  default     = "us-east-1"
}

variable "cloudfront_distribution_arn" {
  description = "CloudFront distribution ARN to attach WAF. Leave empty to skip association."
  type        = string
  default     = ""
}

variable "waf_rate_limit_per_5m" {
  description = "Max requests per IP in a 5-minute window before block."
  type        = number
  default     = 2000
}

variable "log_retention_days" {
  description = "CloudWatch log retention period."
  type        = number
  default     = 90
}

variable "siem_archive_bucket_name" {
  description = "Optional existing bucket name for SIEM archive."
  type        = string
  default     = ""
}

variable "siem_archive_retention_days" {
  description = "Retention period for SIEM archive objects."
  type        = number
  default     = 2555
}

variable "siem_destination_arn" {
  description = "CloudWatch Logs subscription destination ARN (Kinesis/Lambda/Firehose) for SIEM forwarding."
  type        = string
  default     = ""
}

variable "siem_subscription_role_arn" {
  description = "IAM role ARN used by CloudWatch Logs subscription filter if destination requires it."
  type        = string
  default     = ""
}

variable "protected_resource_arns" {
  description = "List of resource ARNs to protect with AWS Backup (RDS/EBS/EFS)."
  type        = list(string)
  default     = []
}

variable "backup_cron_schedule" {
  description = "AWS Backup cron schedule for daily backups."
  type        = string
  default     = "cron(0 5 * * ? *)"
}

variable "backup_retention_days" {
  description = "Backup retention period in days."
  type        = number
  default     = 35
}

variable "tags" {
  description = "Additional tags to apply to resources."
  type        = map(string)
  default     = {}
}
