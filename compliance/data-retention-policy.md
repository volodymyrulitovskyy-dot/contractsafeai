# Data Retention Policy

**Version:** 1.0 | **Effective:** 2026-02-20

## 1. Retention Periods

| Data Type | Default Retention | Configurable | Legal Hold Override |
|-----------|-------------------|-------------|-------------------|
| Contract Documents | 7 years | Yes | Yes |
| Extracted Data | 7 years | Yes | Yes |
| Audit Logs | 7 years | No (minimum) | Yes |
| User Activity Logs | 2 years | No (minimum) | Yes |
| Chat History | 1 year | Yes | Yes |
| Embeddings/Vectors | Same as document | Yes | Yes |

## 2. Legal Hold
- Legal holds prevent ALL deletion of associated data
- Only Owner role can place/release legal holds
- Legal hold events are logged in append-only audit trail
- Data under legal hold is retained indefinitely until hold is released

## 3. Deletion Workflow
1. Data reaches retention period end date
2. System checks for active legal holds
3. If no hold: data marked for deletion
4. 30-day grace period before permanent deletion
5. Permanent deletion with audit log entry

## 4. Tenant Data Deletion
- Tenant cancellation triggers data deletion workflow
- 90-day grace period for reactivation
- After grace period: all tenant data permanently deleted
- Confirmation required from tenant Owner

## 5. Technical Implementation
- Retention policies stored in `retention_policies` table per tenant
- Automated worker checks retention compliance daily
- Deletion operations logged in audit trail
- Backups follow same retention schedule
