# AI Coding Agent Master Prompt

> **Supersedes older “decouple phone from PIN” audit wording (2026-12-06):** door User ID = `Member.client_id` = 10-digit mobile. Canonical rule: `.cursor/rules/biometric-client-id.mdc` and `docs/PUNCH_INTEGRATION.md`.

## Objective

You are tasked with upgrading and extending our gym management application into a production-grade, multi-tenant software system. This system will replace an existing provider (GymOwl) while retaining the gym’s existing attendance hardware: an **eSSL X2008 biometric terminal**.

Before writing code or running migrations, review this entire document and the referenced audit artifacts located under `Downloads/Gym_Software_Audit/`.

## Mandatory Engineering Rules

1. **Inspect before editing**: Run Git status and inspect existing models, views, and templates. Never overwrite working features or assume an unverified stack.
2. **Preserve existing functionality**: The current repository has working member listings and an initial biometric check-in ingestion pipeline. Extend and refactor carefully; do not start from scratch.
3. **Hardware Biometric Identity Rule (`client_id` == 10-digit mobile == Reader User ID)**:
   - **CONFIRMED BY GYM OWNER**: Reader User ID / ATTLOG PIN = `Member.client_id` = **10-digit mobile** (no `+91`). Reg No is never the door PIN. See `.cursor/rules/biometric-client-id.mdc` and `docs/PUNCH_INTEGRATION.md`.
   - Phone stays E.164 (`+91...`) in DB; door ops use `member.terminal_pin` / `client_id` / `DeviceUserMapping.device_user_id` (same 10 digits).
   - ATTLOG match order: active mapping → `Member.client_id` → phone digit/E.164 fallback.
   - Unmapped PINs → `/members/punches/unmapped/` for manual link.
   - Provision / ENROLL / BLOCK with User ID = that 10-digit `client_id` (firmware requires numeric PINs).
4. **Hardware safety boundary**:
   - Never send live biometric enrollment or deletion commands to the physical eSSL device without prior controlled testing and explicit owner approval.
   - Do not attempt to contact, probe, or replay traffic to the previous provider’s IP address (`223.235.65.153`).
   - Treat the device integration as an asynchronous push-receiver and command-acknowledgement pattern.
5. **Multi-tenant by design**: Scope members, plans, payments, attendance records, staff, and devices by tenant/gym.
6. **No raw secrets or biometric template storage**:
   - Never store passwords, plain API tokens, or raw biometric templates (face/fingerprint data) in the application database or audit logs.
   - Sensitive actions must generate structured audit logs.

## Reference Documentation Index

Before implementing any module, review its research file:

- **System Architecture & Database Blueprint**: `05_TECHNICAL_BLUEPRINT/SYSTEM_ARCHITECTURE.md` and `DATABASE_DESIGN.md`
- **eSSL X2008 ADMS Integration Guide**: `05_TECHNICAL_BLUEPRINT/DEVICE_ADMS_INTEGRATION.md`
- **Feature Priority & Gap Matrix**: `04_COMPARATIVE_ANALYSIS/FEATURE_PRIORITY_MATRIX.md`
- **GymOwl Module Documentation**: `02_EXISTING_SOFTWARE/MODULE_DOCUMENTATION/`
- **Our Application Module Documentation**: `03_OUR_SOFTWARE/MODULE_DOCUMENTATION/`
- **Design System & UI Guidelines**: `04_COMPARATIVE_ANALYSIS/UI_UX_COMPARISON.md`

## Prioritized Implementation Roadmap

Implement features strictly in the following dependency order:

### Phase 1: Tenant & Member Data Model Refactoring (P0)
- Introduce explicit tenant scoping across all core tables.
- Refactor the member model:
  - Phone normalized to E.164 (`+91...`) with a tenant-scoped unique constraint.
  - `DeviceUserMapping.device_user_id` = `Member.client_id` (10-digit mobile) for ADMS enroll, BLOCK/UNBLOCK, and punch resolution.
- Build a multi-step Member Registration flow:
  1. Personal Information (Name, Phone, Email, Gender, DOB).
  2. Plan Selection (linking to active Membership Packages).
  3. Payment Collection (Amount, Mode, Reference).
  4. Device Mapping confirmation.
- Add member search and filters (Plan, Series, Status, Expiry).

### Phase 2: Membership Packages & Subscriptions (P0)
- Implement configurable Membership Plans:
  - Plan categories (General Training, Personal Training, etc.).
  - Duration (Months/Days), session limits, base price, tax rate, and active status toggles.
- Build a subscription ledger:
  - Track start date, end date, add-on days, assigned trainer, and status (Active, Expired, Frozen).
  - Handle renewals without deleting historic subscription records.

### Phase 3: Attendance Ingest & eSSL X2008 ADMS Integration (P0)
- Implement the dedicated ADMS receiver endpoints:
  - `GET /iclock/cdata.aspx` (Registration & options handshake).
  - `POST /iclock/cdata.aspx` (Push attendance records - `ATTLOG`).
  - `GET /iclock/getrequest.aspx` (Command polling queue).
  - `GET /iclock/devicecmd.aspx` (Command result acknowledgement).
  - `GET /iclock/ping.aspx` (Heartbeat).
- Ingest raw punches into an append-only `AttendanceIngestEvent` table.
- Derive daily member attendance records from verified punches.
- Provide an **Unmapped Punches Queue**:
  - Allow administrators to map unmatched device PINs to members.
  - Require explicit confirmation and record audit logs.
  - Never automatically overwrite a member’s phone number.

### Phase 4: Payments, Invoices & Financial Tracking (P0)
- Implement payment transactions:
  - Support Cash, UPI, Card, and Bank Transfer modes.
  - Support partial payments, advance payments, and pending dues tracking.
  - Generate sequential tax invoices/receipts with SGST/CGST breakdown.
- Build a Payments & Invoices dashboard showing daily collections and outstanding balances.

### Phase 5: Reporting & Analytics (P1)
- Develop filtered reporting tables with CSV/XLSX export triggers:
  - **Sales Report**: Filterable by date, payment mode, plan type, and tax breakdown.
  - **Attendance Report**: Multi-day attendance tracking, sessions attended vs. total, and trainer assignments.
  - **Due Membership Report**: Members expiring soon or with pending balances.

### Phase 6: Staff, Trainers & Access Control (P1)
- Implement employee management:
  - Roles: Administrator, Manager, Trainer, Housekeeping.
  - Trainer-to-member assignment.
  - Employee attendance tracking.

### Phase 7: CRM & Lead Management (P2)
- Build out the lead tracking pipeline:
  - Lead sources, inquiry status, and follow-up reminders.
  - One-click lead conversion into an active member profile.

## Acceptance Criteria Checklist

- [ ] All database migrations run cleanly forwards and backwards.
- [ ] Phone number normalization and uniqueness are enforced at the database level.
- [ ] Door User ID / ATTLOG PIN equals `Member.client_id` (10-digit mobile); `DeviceUserMapping.device_user_id` matches; never use Reg No as PIN.
- [ ] Biometric attendance events are ingested, deduplicated, and matched against `DeviceUserMapping`.
- [ ] Unmatched biometric punches appear in the unmapped queue and can be safely resolved.
- [ ] Payments generate immutable receipts with correct tax breakdowns.
- [ ] All report exports produce valid spreadsheets with matching row counts.
- [ ] System passes automated test suites for models, services, and API endpoints.
- [ ] Django `DEBUG = False` in production-like staging environments.

Begin by running Git status and reading `05_TECHNICAL_BLUEPRINT/DEVICE_ADMS_INTEGRATION.md`.
