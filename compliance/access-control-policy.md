# Access Control Policy

**Version:** 1.0 | **Effective:** 2026-02-20

## 1. Authentication
- Email + password authentication (minimum 12 characters, complexity enforced)
- JWT-based sessions with configurable expiration (default: 60 minutes)
- MFA-ready design (TOTP implementation planned)
- Failed login attempts logged and monitored
- Account lockout after 5 consecutive failures (planned)

## 2. Authorization (RBAC)
| Role | Capabilities |
|------|-------------|
| Owner | Full access, tenant admin, legal hold management, user management |
| Admin | Manage contracts, users, playbooks, run exports |
| Member | Create/edit contracts, upload documents, use search/chat |
| Viewer | Read-only access to contracts and extracted data |

## 3. Multi-Tenancy Isolation
- Every database record includes `tenant_id` foreign key
- All queries enforce tenant_id filter at application layer
- Database indexes on tenant_id for performance
- Cross-tenant access is architecturally impossible through the API

## 4. Session Management
- JWT tokens include: user_id, tenant_id, role, expiration, unique JTI
- Token expiration enforced on every request
- Session state is stateless (JWT-based)
- Token revocation via Redis blacklist (planned)

## 5. Access Reviews
- Quarterly access review reports available via /security/access-review endpoint
- Reports include: all users, roles, last login times, active status
- Inactive users (no login >90 days) flagged for review

## 6. Privileged Access
- Owner role limited to one user per tenant at creation
- Admin role assignment requires Owner approval
- All role changes logged in audit trail
