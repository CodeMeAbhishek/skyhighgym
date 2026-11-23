# Security, Privacy & Compliance Specifications

## 1. Personal Data Protection
- **Phone Number Normalization**: Validated and stored in strict E.164 format. Phone numbers are protected by tenant-scoped unique constraints.
- **Aadhaar Data Minimization**: Do NOT store full 12-digit Aadhaar numbers in plain text. If identity verification is legally required, store only masked values (e.g. `XXXX-XXXX-1234`) or document verification hashes.
- **Biometric Template Protection**: Raw biometric face templates and fingerprint minutiae must NEVER be stored in the central web application database. Biometric templates remain resident on the physical terminals.

## 2. Terminal Network Isolation
- The ADMS push receiver must implement strict device serial allowlisting.
- Terminals must communicate over an authenticated relay or dedicated VPN/tunnel when public routing is required.
- Do NOT expose plain HTTP administrative controls to the public internet.

## 3. Production Hardening
- Enforce `DEBUG = False` across all non-local deployment environments.
- Enforce CSRF protection, secure cookie flags (`HttpOnly`, `SameSite=Lax`, `Secure`), and strict Content Security Policies.
