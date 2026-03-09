# AWS Security Baseline (WAF + SIEM + Backup + KMS)

This Terraform module provisions a production security baseline for `contract.AI`:

- KMS key with rotation enabled
- CloudWatch log groups encrypted with KMS
- SIEM/archive S3 bucket (versioned + KMS + lifecycle retention)
- CloudFront WAFv2 Web ACL (managed rule sets + rate limiting)
- Optional WAF association to a CloudFront distribution
- AWS Backup vault/plan/selection for protected resources
- GuardDuty + SecurityHub enablement
- Optional CloudWatch Logs subscription filter to external SIEM destination

## Prerequisites

- Terraform `>= 1.6`
- AWS provider credentials with permissions for:
  - `wafv2`, `cloudwatch`, `kms`, `s3`, `backup`, `iam`, `securityhub`, `guardduty`
- If using CloudFront WAF association, provide the distribution ARN.
- If using SIEM forwarding, provide destination ARN and role ARN if required.

## Quick Start

```bash
cd infrastructure/aws-security
terraform init
terraform plan \
  -var="environment=production" \
  -var="aws_region=us-east-1" \
  -var="cloudfront_distribution_arn=arn:aws:cloudfront::<account-id>:distribution/<dist-id>" \
  -var='protected_resource_arns=["arn:aws:rds:us-east-1:<account-id>:db:<db-id>"]'
terraform apply
```

## Notes

- WAF uses `CLOUDFRONT` scope and is managed through `us-east-1` by design.
- `protected_resource_arns` can include RDS/EBS/EFS resources.
- Default SIEM log archive retention is ~7 years (`2555` days).
- This module does not create application compute/database resources; it hardens observability and security controls around them.
