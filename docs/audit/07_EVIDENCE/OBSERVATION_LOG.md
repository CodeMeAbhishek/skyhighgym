# Observation & Evidence Log

This log chronicles the primary observational events during the audit.

| Observation ID | Target Application | Screen / Action | Evidence Classification | Key Finding / Artifact |
|---|---|---|---|---|
| EV-REA-001 | GymOwl | `/dashboard` | RUNTIME EVIDENCE | Dashboard metrics, follow-up queue, navigation links |
| EV-REA-002 | GymOwl | `/members/list` | RUNTIME EVIDENCE | Member segmentation, XLS triggers, row actions |
| EV-REA-003 | Our App | `/members/` | RUNTIME EVIDENCE | Member directory, series filters, GP/PP columns |
| EV-REA-004 | GymOwl | `/biometric/list` | RUNTIME EVIDENCE | 2x eSSL AI MARS Face terminals registered |
| EV-REA-005 | GymOwl | `/payment/list` | RUNTIME EVIDENCE | Revenue counters, payment mode columns, row actions |
| EV-REA-006 | GymOwl | `/expenses/list` | RUNTIME EVIDENCE | Expense ledger, Add Expense modal |
| EV-REA-007 | GymOwl | `/employees/list` | RUNTIME EVIDENCE | Staff directory, role badges, Add Employee modal |
| EV-REA-008 | Our App | `/members/attendance/` | RUNTIME EVIDENCE | Biometric face check-in feed, unmapped queue |
| EV-REA-009 | Our App | `/members/add/` | RUNTIME EVIDENCE | Add Member form coupling phone to biometric PIN |
| EV-REA-010 | Our App | `/crm/` | RUNTIME EVIDENCE | CRM lead metrics and pipeline cards |
| EV-REA-011 | GymOwl | `/enquiry/list` | RUNTIME EVIDENCE | CRM lead intake, Add Enquiry modal with 30+ fields |
| EV-REA-012 | GymOwl | `/follow-up/list` | RUNTIME EVIDENCE | Follow-up automation queue (1,980+ tasks) |
| EV-REA-013 | GymOwl | `/employees/access-control` | RUNTIME EVIDENCE | Granular role-based permission matrix |
| EV-REA-014 | GymOwl | `/payment/invoice-detail` | RUNTIME EVIDENCE | Full GST Tax Invoice with SAC 999723, CGST/SGST |
| EV-REA-015 | GymOwl | `/members/profile/sale/fresh` | RUNTIME EVIDENCE | Fresh Sale / Member Onboarding form specification |
| EV-REA-016 | GymOwl | Payment row menu | RUNTIME EVIDENCE | Edit Invoice, Change Payment Date, Email Invoice |
| EV-REA-017 | GymOwl | Membership row menu | RUNTIME EVIDENCE | Transfer, Freeze, Upgrade, Renew, Resale, Add-On Days |
| EV-REA-018 | GymOwl | DOM Script Ingestion | STATIC EVIDENCE | Extracted 452 backend Ziggy API routes |
