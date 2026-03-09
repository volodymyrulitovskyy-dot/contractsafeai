output "kms_key_arn" {
  description = "KMS key ARN for data encryption."
  value       = aws_kms_key.contract_data.arn
}

output "waf_web_acl_arn" {
  description = "WAF Web ACL ARN."
  value       = aws_wafv2_web_acl.portal.arn
}

output "siem_archive_bucket" {
  description = "S3 bucket name used for SIEM/archive logs."
  value       = aws_s3_bucket.siem_archive.bucket
}

output "backup_vault_name" {
  description = "AWS Backup vault name."
  value       = aws_backup_vault.primary.name
}

output "api_log_group_name" {
  description = "CloudWatch log group for API logs."
  value       = aws_cloudwatch_log_group.api.name
}
