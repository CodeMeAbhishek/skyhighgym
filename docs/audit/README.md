# Gym Software Audit — Master Documentation Package

## Project Overview

This repository contains the complete, evidence-backed product and technical audit comparing **GymOwl** (the existing SaaS management software used by the client) and **Our In-House Gym Management Application** (the replacement Django software currently under development).

The client has decided to transition to our software. This audit provides the product architecture, comparative analysis, gap specifications, hardware integration design, and an AI coding-agent master prompt to guide automated development.

## Starting URLs & Scope Boundaries

- **Application A (Reference Product)**: `https://admin.gymowl.in/dashboard`
- **Application B (Target Product)**: `http://localhost:8000/members/`
- **Hardware Integration Target**: `eSSL X2008` (ZAM180_TFT platform, ADMS Push Mode)
- **Primary Operational Constraint (updated 2026-12-06)**: Reader User ID / ATTLOG PIN = `Member.client_id` = **10-digit mobile** (same digits as phone, no `+91`). Reg No is never the door PIN. Older “decouple phone from PIN” notes below are superseded for SHG ops — see `.cursor/rules/biometric-client-id.mdc` and `docs/PUNCH_INTEGRATION.md`.
- **Live ops (updated 2026-12-24)**: Punches via Cloudflare ADMS (Fly pull removed). SMS gateway `sms.skyhighgym.fitness` is live (`SMS_LIVE=True` on Render). Birthday, due reminders, and the automatic attendance follow-up SMS always send. Payment / thank-you SMS and the Need follow-up button follow Config Allow SMS, which is off as of 2026-12-24 evening. Allow Email is still off. Email Report is at `/members/reports/emails/`. Hidden members stay out of finance totals, every export including the owner backup, public invoice links, and digest names until unhide. SHG Photos current APK is **1.1.9+12**. Historical go-live note: `10_SCREEN_PARITY/57_session_2026-12-08.md`. Day log: `10_SCREEN_PARITY/59_session_2026-12-22.md`. Vault: `10_SCREEN_PARITY/57_hidden_member_vault.md`.
- **Audit Execution Mode**: Strictly read-only discovery. No production data, settings, communications, or device configurations were modified.

## Master Documentation Directory Structure

```
Gym_Software_Audit/
|-- README.md                                  # This master navigation index
|-- 00_EXECUTIVE_SUMMARY.md                    # Consolidated findings & strategic recommendations
|-- 02_EXISTING_SOFTWARE/                      # Complete GymOwl reconnaissance
|   |-- APPLICATION_SITEMAP.md                 # Complete observable navigation & route map
|   |-- MODULE_DOCUMENTATION/
|   |   |-- MEMBERS/README.md                  # Member management (Base64 embedded screenshot)
|   |   |-- MEMBERSHIP/README.md               # Membership packages & plans (Base64 embedded screenshot)
|   |   |-- BIOMED/README.md                   # Biometric devices & hardware (Base64 embedded screenshot)
|   |   `-- [Other Modules...]
|   `-- SCREENSHOTS/                           # High-resolution original captures
|-- 03_OUR_SOFTWARE/                           # In-house application audit
|   |-- APPLICATION_SITEMAP.md                 # Observable routes & discovered Django URL patterns
|   |-- MODULE_DOCUMENTATION/
|   |   |-- MEMBERS/README.md                  # Members directory & registration form (Base64 embedded)
|   |   |-- ATTENDANCE/README.md               # Attendance & unmapped punch queue (Base64 embedded)
|   |   `-- [Other Modules...]
|   `-- SCREENSHOTS/                           # High-resolution original captures
|-- 04_COMPARATIVE_ANALYSIS/                   # Feature-by-feature comparative evaluation
|   `-- FEATURE_PRIORITY_MATRIX.md             # Prioritized gap analysis (P0 to P3)
|-- 05_TECHNICAL_BLUEPRINT/                    # System architecture & hardware specs
|   `-- DEVICE_ADMS_INTEGRATION.md             # eSSL X2008 ADMS wire protocol & relay architecture
|-- 06_IMPLEMENTATION_ROADMAP/                 # Engineering execution specifications
|   `-- AI_CODING_AGENT_MASTER_PROMPT.md       # Master prompt for Cursor Agent / autonomous coders
|-- 07_EVIDENCE/                               # Sanitized REA evidence & public citations
|   |-- SCREENSHOT_INDEX.md                    # Master screenshot catalog
|   `-- public_research_sources.json           # Grounded citations ledger for ADMS protocols
|-- 08_DELIVERABLES/                           # Compiled executive artifacts
|   `-- Gym_Software_Audit_Complete_Report.docx# Formatted Word document
`-- 09_PROGRESS/                               # Session tracking and resumability
    |-- AUDIT_PROGRESS.md                      # Audit progress log
    `-- RESUME_CONTEXT.md                      # Browser and CDP session resumption state
```

## Critical Architectural Findings

1. **Decoupling Member Phone from Device PIN**:
   - In our current local application, the Add Member form labels the phone field as *“Phone (unique — biometric PIN)”*.
   - In GymOwl and on the physical attendance device, user IDs/PINs are numeric terminal identifiers.
   - **Mandatory Refactoring**: Normalize mobile numbers to E.164 (`+91...`) for member identity, and introduce a separate `DeviceUserMapping` table to link members to terminal PINs without automatic renumbering.
2. **eSSL X2008 ADMS Push Integration**:
   - The device communicates in push mode over HTTP/HTTPS, initiating requests to endpoints like `/iclock/cdata.aspx` and `/iclock/getrequest.aspx`.
   - A dedicated, secured ingress gateway is required to decouple live hardware traffic from core application business logic.
   - Live mutation commands (user deletion, biometric template updates) must remain disabled until a formal, approved hardware acceptance test is conducted.
3. **Core Functional Gaps in Our Application**:
   - Needs a dedicated Membership Package configuration model (pricing, session limits, duration).
   - Needs an immutable Payment ledger with GST invoices (SGST/CGST breakdown).
   - Needs multi-day Attendance and Sales reporting with spreadsheet export capabilities.
   - Needs a Staff & Trainer management module with member assignment.

## Development Handoff

To proceed with implementing the upgrades, pass `06_IMPLEMENTATION_ROADMAP/AI_CODING_AGENT_MASTER_PROMPT.md` directly to your AI coding agent (e.g. Cursor Agent).
