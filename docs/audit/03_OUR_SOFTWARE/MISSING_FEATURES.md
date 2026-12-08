# Our Application — Missing Features & Functional Gaps

This document identifies all capabilities observed in GymOwl that are currently absent, partial, or requiring redesign in our local application.

## 1. Architectural & Safety Gaps
- **Door PIN labeling (SSOT 2026-12-06)**: Door User ID = `Member.client_id` = 10-digit mobile. Prefer explicit Client ID / Door PIN UI; do not treat Reg No as PIN. See `.cursor/rules/biometric-client-id.mdc`.
- **Production Hardening (`DEBUG = True`)**: The application runs with Django Debug mode enabled, leaking internal URL configurations and stack traces on 404 errors (such as `/attendance/`).

## 2. Missing Core Modules
- **Membership Package Configuration**: No administrative interface to define plans, duration units, session caps, tax rates, or pricing tiers.
- **Dedicated Financial Invoicing Ledger**: No sequential GST tax invoice generation, SGST/CGST tax computation, receipt printing, or partial payment log.
- **Biometric Device Registry**: No screen to register, monitor, or manage physical attendance terminals (IP, serial, last seen, sync status).
- **Staff, Trainer & HR Management**: No employee directory, role assignment, trainer-member allocation, or staff shift/attendance tracking.
- **Multi-Day & Historical Reporting**: No multi-day attendance reports, sales reports, balance due ledgers, or PT commission summaries.
- **Group Class Scheduling**: No group class scheduling, trainer assignment, or member booking system.
- **Workouts & Diet Plans**: No template repositories for exercise cards or nutrition charts.
