# Encryption and Key Management Policy

**ContractSaveAI** | Version 1.0 | Effective Date: 2024-01-01

## 1. Purpose

This policy defines requirements for encryption of data at rest and in transit, and establishes procedures for cryptographic key management to protect the confidentiality and integrity of customer contract data.

## 2. Scope

All systems, applications, and services that process, store, or transmit ContractSaveAI data.

## 3. Encryption Standards

### 3.1 Data in Transit
| Component | Protocol | Minimum Version | Cipher Suite |
|-----------|----------|----------------|-------------|
| Web Application | TLS | 1.2 | ECDHE-RSA-AES256-GCM-SHA384 |
| API Endpoints | TLS | 1.2 | ECDHE-RSA-AES256-GCM-SHA384 |
| Database Connections | TLS | 1.2 | AES-256-GCM |
| Internal Services | mTLS | 1.2 | ECDHE-ECDSA-AES256-GCM |
| S3/Object Storage | TLS | 1.2 | AES-256 |

### 3.2 Data at Rest
| Data Type | Algorithm | Key Size | Implementation |
|-----------|-----------|----------|---------------|
| Database | AES-256-CBC | 256-bit | PostgreSQL TDE or volume encryption |
| Object Storage | AES-256-GCM | 256-bit | Server-side encryption (SSE-S3/SSE-KMS) |
| Backups | AES-256-GCM | 256-bit | Encrypted before transfer |
| Secrets/Config | AES-256-GCM | 256-bit | Vault/KMS encrypted |

### 3.3 Application-Level Encryption
| Data Type | Method | Notes |
|-----------|--------|-------|
| Passwords | bcrypt | Cost factor ≥ 12, unique salt per password |
| JWT Tokens | HMAC-SHA256 | Rotating secret key |
| API Keys | SHA-256 hash | Stored hashed, displayed once |
| PII Fields | AES-256-GCM | Per-tenant encryption key |
| File Hashes | SHA-256 | Integrity verification |

## 4. Key Management

### 4.1 Key Hierarchy
```
Master Key (KMS)
├── Tenant Encryption Key (TEK)
│   ├── Data Encryption Key (DEK) - Database
│   ├── Data Encryption Key (DEK) - Object Storage
│   └── Data Encryption Key (DEK) - Backups
├── TLS Certificate Private Keys
└── JWT Signing Keys
```

### 4.2 Key Lifecycle

| Phase | Requirement |
|-------|------------|
| Generation | Generated using CSPRNG (cryptographically secure PRNG) |
| Storage | Stored in KMS/Vault, never in application code or config files |
| Distribution | Encrypted in transit, least-privilege access |
| Rotation | See rotation schedule below |
| Archival | Archived keys retained for decryption of historical data |
| Destruction | Secure deletion with verification, logged |

### 4.3 Key Rotation Schedule

| Key Type | Rotation Period | Method |
|----------|----------------|--------|
| Master Key | Annually | KMS automatic rotation |
| Tenant Encryption Keys | Annually | Re-encrypt with new key |
| JWT Signing Key | 90 days | Dual-key overlap period |
| TLS Certificates | Before expiry (auto-renew) | ACME/Let's Encrypt |
| Database Encryption Key | Annually | Re-encryption during maintenance |
| API Keys | On demand / 365 days | User-initiated regeneration |

## 5. Prohibited Practices

- Storing encryption keys alongside encrypted data
- Using deprecated algorithms (DES, 3DES, MD5, SHA-1, RC4, SSL 3.0, TLS 1.0/1.1)
- Hardcoding keys or secrets in source code
- Transmitting keys via email or unencrypted channels
- Using the same key for multiple purposes
- Disabling certificate validation in production

## 6. Certificate Management

### 6.1 TLS Certificates
- Automated provisioning via ACME protocol
- Minimum 2048-bit RSA or 256-bit ECDSA
- Monitored for expiry (alert 30 days before)
- Certificate Transparency logging enabled

### 6.2 Internal Certificates
- Internal CA for service-to-service mTLS
- Short-lived certificates (24-hour validity)
- Automated rotation via service mesh

## 7. Compliance Mapping

| Requirement | SOC 2 Control | ISO 27001 Control |
|------------|---------------|-------------------|
| Encryption in transit | CC6.1, CC6.7 | A.10.1.1, A.13.1.1 |
| Encryption at rest | CC6.1 | A.10.1.1 |
| Key management | CC6.1 | A.10.1.2 |
| Certificate management | CC6.7 | A.10.1.1 |

## 8. Monitoring and Audit

- All key operations logged to audit trail
- Failed decryption attempts trigger alerts
- Key access reviewed quarterly
- Certificate expiry monitored continuously
- Annual cryptographic assessment

## Document Control

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2024-01-01 | Security Team | Initial release |
