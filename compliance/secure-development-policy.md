# Secure Development Lifecycle Policy

**ContractSaveAI** | Version 1.0 | Effective Date: 2024-01-01

## 1. Purpose

This policy establishes secure coding standards, security review processes, and vulnerability management practices for the ContractSaveAI development lifecycle.

## 2. Scope

All application code, infrastructure code, third-party integrations, and CI/CD pipelines.

## 3. Secure Coding Standards

### 3.1 OWASP Top 10 Controls

| Risk | Control | Implementation |
|------|---------|---------------|
| A01: Broken Access Control | RBAC + tenant isolation | Middleware enforces tenant_id on every query |
| A02: Cryptographic Failures | AES-256, bcrypt, TLS 1.2+ | See Encryption Policy |
| A03: Injection | Parameterized queries | SQLAlchemy ORM, no raw SQL |
| A04: Insecure Design | Threat modeling | Design reviews for new features |
| A05: Security Misconfiguration | Hardened defaults | Security headers, minimal permissions |
| A06: Vulnerable Components | Dependency scanning | Automated safety/dependabot checks |
| A07: Auth Failures | JWT + rate limiting | Token expiry, account lockout |
| A08: Data Integrity | Input validation | Pydantic schemas, content-type verification |
| A09: Logging Failures | Structured audit logging | Append-only audit trail, no PII in logs |
| A10: SSRF | URL validation | Allowlisted external services only |

### 3.2 Input Validation Rules
- All user input validated via Pydantic schemas
- File uploads: magic byte verification + extension check + size limits
- SQL: exclusively parameterized queries via ORM
- HTML: no user-generated HTML rendered (React auto-escapes)
- URLs: validated format, allowlisted domains for external calls
- File paths: no user-controlled path traversal

### 3.3 Authentication & Session Security
- Passwords: minimum 12 characters, complexity requirements
- JWT tokens: signed with HMAC-SHA256, 60-minute expiry
- No session data in URLs or local storage (HTTP-only cookies for production)
- CSRF protection via SameSite cookie + origin header validation
- Rate limiting: 60 requests/minute per user

### 3.4 Multi-Tenant Isolation
- Every database query includes `tenant_id` filter
- Middleware validates tenant context from JWT
- No cross-tenant data access at any layer
- Tenant ID validated against authenticated user
- Integration tests verify tenant isolation

## 4. Development Workflow

### 4.1 Branch Strategy
```
main (protected)
├── develop
│   ├── feature/TICKET-description
│   ├── bugfix/TICKET-description
│   └── security/TICKET-description
└── hotfix/TICKET-description (from main)
```

### 4.2 Pull Request Requirements
- [ ] Code review by at least one team member
- [ ] All automated tests passing
- [ ] No new security warnings from SAST
- [ ] Dependency audit clean
- [ ] Documentation updated if needed
- [ ] Security review for auth/data/API changes

### 4.3 Pre-Commit Checks
- Linting (ruff for Python, ESLint for TypeScript)
- Type checking (mypy, TypeScript compiler)
- Secret scanning (detect-secrets)
- Formatting (black for Python, Prettier for TS)

## 5. Security Testing

### 5.1 Automated Testing Pipeline

| Test Type | Tool | Frequency | Gate |
|-----------|------|-----------|------|
| Unit Tests | pytest | Every PR | Must pass |
| SAST | Bandit, Semgrep | Every PR | No high/critical |
| Dependency Scan | Safety, npm audit | Every PR | No known CVEs |
| Secret Scan | detect-secrets | Every PR | No secrets |
| Integration Tests | pytest + TestClient | Every PR | Must pass |
| Security Tests | Custom suite | Every PR | Must pass |
| DAST | OWASP ZAP | Weekly | Report reviewed |
| Penetration Test | Third-party | Annually | Findings remediated |

### 5.2 Security Test Categories
- Cross-tenant data access attempts
- Authentication bypass attempts
- SQL injection vectors
- XSS payload testing
- File upload malware/path traversal
- Rate limit enforcement
- JWT manipulation (expired, forged, wrong tenant)
- Oversized input handling

## 6. Dependency Management

### 6.1 Approved Sources
- Python: PyPI (with hash verification)
- Node.js: npm registry (with lockfile integrity)
- Docker: Official images from Docker Hub / verified publishers

### 6.2 Vulnerability Response

| Severity | Response Time | Action |
|----------|--------------|--------|
| Critical (CVSS ≥ 9.0) | 24 hours | Emergency patch |
| High (CVSS 7.0-8.9) | 7 days | Priority update |
| Medium (CVSS 4.0-6.9) | 30 days | Scheduled update |
| Low (CVSS < 4.0) | 90 days | Next release cycle |

## 7. Secrets Management

- No secrets in source code (enforced by pre-commit hooks)
- Environment variables for runtime configuration
- Vault/KMS for production secrets
- Separate secrets per environment (dev/staging/prod)
- Secret rotation documented and automated where possible

## 8. Incident Response for Code Vulnerabilities

1. **Discovery**: Via scanning, testing, or report
2. **Triage**: Assess severity and blast radius
3. **Containment**: Disable affected feature if needed
4. **Fix**: Develop and review patch
5. **Deploy**: Emergency deployment if critical
6. **Verify**: Confirm fix and regression test
7. **Communicate**: Notify affected customers if data impact

## 9. Training Requirements

| Role | Training | Frequency |
|------|----------|-----------|
| All Developers | OWASP Top 10 | Annually |
| Backend Developers | Secure API Design | Annually |
| Frontend Developers | XSS/CSRF Prevention | Annually |
| DevOps/SRE | Infrastructure Security | Annually |
| New Hires | Security Onboarding | At hire |

## 10. Compliance Mapping

| Practice | SOC 2 Control | ISO 27001 Control |
|----------|---------------|-------------------|
| Secure SDLC | CC8.1 | A.14.2.1 |
| Code Review | CC8.1 | A.14.2.3 |
| Security Testing | CC7.1 | A.14.2.8 |
| Dependency Management | CC6.1 | A.14.2.4 |
| Change Management | CC8.1 | A.14.2.2 |

## Document Control

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2024-01-01 | Security Team | Initial release |
