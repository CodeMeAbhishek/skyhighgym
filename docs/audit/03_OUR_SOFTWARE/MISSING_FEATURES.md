# Our Application — Missing Features & Functional Gaps

This document identifies all capabilities observed in GymOwl that are currently absent, partial, or requiring redesign in our local application.

## 1. Architectural & Safety Gaps
- **Coupling of Phone Number to Biometric PIN**: The Add Member UI labels phone as *“Phone (unique — biometric PIN)”*. This violates our migration requirement to decouple phone numbers from device PINs.
- **Production Hardening (`DEBUG = True`)**: The application runs with Django Debug mode enabled, leaking internal URL configurations and stack traces on 404 errors (such as `/attendance/`).

## 2. Missing Core Modules
- **Membership Package Configuration**: No administrative interface to define plans, duration units, session caps, tax rates, or pricing tiers.
- **Dedicated Financial Invoicing Ledger**: No sequential GST tax invoice generation, SGST/CGST tax computation, receipt printing, or partial payment log.
- **Biometric Device Registry**: No screen to register, monitor, or manage physical attendance terminals (IP, serial, last seen, sync status).
- **Staff, Trainer & HR Management**: No employee directory, role assignment, trainer-member allocation, or staff shift/attendance tracking.
- **Multi-Day & Historical Reporting**: No multi-day attendance reports, sales reports, balance due ledgers, or PT commission summaries.
- **Group Class Scheduling**: No group class scheduling, trainer assignment, or member booking system.
- **Workouts & Diet Plans**: No template repositories for exercise cards or nutrition charts.
