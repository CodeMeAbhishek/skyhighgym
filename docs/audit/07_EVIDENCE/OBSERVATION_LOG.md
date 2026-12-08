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
| EV-REA-009 | Our App | `/members/add/` | RUNTIME EVIDENCE (historical UI copy) | Form labeled phone as biometric PIN — now SSOT: `client_id` = 10-digit mobile = door PIN (see biometric-client-id rule) |
| EV-REA-010 | Our App | `/crm/` | RUNTIME EVIDENCE | CRM lead metrics and pipeline cards |
| EV-REA-011 | GymOwl | `/enquiry/list` | RUNTIME EVIDENCE | CRM lead intake, Add Enquiry modal with 30+ fields |
| EV-REA-012 | GymOwl | `/follow-up/list` | RUNTIME EVIDENCE | Follow-up automation queue (1,980+ tasks) |
| EV-REA-013 | GymOwl | `/employees/access-control` | RUNTIME EVIDENCE | Granular role-based permission matrix |
| EV-REA-014 | GymOwl | `/payment/invoice-detail` | RUNTIME EVIDENCE | Full GST Tax Invoice with SAC 999723, CGST/SGST |
| EV-REA-015 | GymOwl | `/members/profile/sale/fresh` | RUNTIME EVIDENCE | Fresh Sale / Member Onboarding form specification |
| EV-REA-016 | GymOwl | Payment row menu | RUNTIME EVIDENCE | Edit Invoice, Change Payment Date, Email Invoice |
| EV-REA-017 | GymOwl | Membership row menu | RUNTIME EVIDENCE | Transfer, Freeze, Upgrade, Renew, Resale, Add-On Days |
| EV-REA-018 | GymOwl | DOM Script Ingestion | STATIC EVIDENCE | Extracted 452 backend Ziggy API routes |
| EV-REA-019 | GymOwl | `/dashboard` (REA MCP) | RUNTIME EVIDENCE | CDP inspect; KPI headings + SPA assets (FollowupDone, NewSaleModal, charts) |
| EV-REA-020 | Our App | `/dashboard/` (REA MCP) | RUNTIME EVIDENCE | CDP inspect; same feature labels present; Django SSR + SHG extras |
| EV-REA-019/020 | Both | Dashboard REA compare | RUNTIME EVIDENCE | Feature-label parity PASS; architecture differs (SPA vs SSR) |
| EV-REA-021 | GymOwl | `/enquiry/list` (REA MCP) | RUNTIME EVIDENCE | Pipeline cards, filters, columns, Add Enquiry modal fields, SPA action modules |
| EV-REA-022 | Our App | `/crm/leads/` (REA MCP) | RUNTIME EVIDENCE | Pipeline tabs/chips, filters, columns, row Sale/Edit/FU/status |
| EV-REA-023 | Our App | `/crm/leads/` post-implement | RUNTIME EVIDENCE | Pipeline cards, ratio, trial cols/filters, named statuses |
| EV-PARITY-01 | Both | Dashboard parity pass | RUNTIME EVIDENCE | SHG ops KPIs, follow-ups, sales strip vs GymOwl dashboard |
| EV-PARITY-02 | Both | Enquiry / Follow-up | RUNTIME EVIDENCE | Pipeline tabs, row status, follow-up queue columns |
| EV-PARITY-03 | Both | Members / Payments | RUNTIME EVIDENCE | Segment strip, payments hub vs GymOwl payment list |
| EV-REA-024 | GymOwl | Renew Plan `/members/profile/sale/renewsale` + sale JS | RUNTIME EVIDENCE | Full renew/fresh/resale field shell (contacts, GST, vax/Aadhaar, plan tabs, tax/payment) |
| EV-REA-025 | GymOwl | Edit Profile + NewSaleModal + EnquiryAddUpdate JS | RUNTIME EVIDENCE | Admission identity + enquiry required/optional labels |
| EV-REA-026 | Our App | `/members/add/`, `/members/<pk>/renew/`, `/crm/leads/add/` | RUNTIME EVIDENCE | SHG wizard / renew / lead form field inventory |
| EV-PARITY-04 | Both | Form field compare (Screen 15) | RUNTIME EVIDENCE | Gap note `15_admission_renew_lead_forms.md` |
| EV-REA-027 | Our App | Admission wizard + renew + lead + edit (post-implement) | RUNTIME EVIDENCE | All F01–F25 closed; E2E create/renew/lead/FU/edit verified |
| EV-REA-028 | GymOwl | Header profile menu (dashboard chrome) | RUNTIME EVIDENCE | CSS `:hover` panel; Theme; Analytics; Configuration; Device Offline (P)/(S); Log Out |
| EV-REA-029 | Our App | Header profile hover menu post-implement | RUNTIME EVIDENCE | Hover/focus-within panel; identity; Analytics/Config/Profile; device status; Log Out |
| EV-REA-030 | GymOwl | Inferred data model (API JSON shapes + routes) | RUNTIME EVIDENCE | No DB DDL; users/gyms/memberships/payments/enquiry/… relations inferred; doc `GYMOWL_INFERRED_DATA_MODEL.md` |
| EV-REA-031 | GymOwl | True DDL hunt + DTO refine | RUNTIME EVIDENCE | OpenAPI/Telescope/migrations absent from SPA; sale/enquiry/biometric field names captured; still no physical FK/UNIQUE DDL |
| EV-REA-032 | GymOwl | Resale Plan `/members/profile/sale/resale?id=` | RUNTIME EVIDENCE | Shared sale shell; title Resale Plan; member `id` only (not membership_id) |
| EV-REA-033 | Our App | `/members/<pk>/resale/` post-implement | RUNTIME EVIDENCE | Resale CTAs; RESALE payment; smoke payment #10 on member 32 |
| EV-REA-034 | GymOwl | Add-On Days modal on memberships | RUNTIME EVIDENCE | add_on_days + remark + Days/Months; POST addon-date-days / remove-addon-days |
| EV-REA-035 | Our App | `/members/<pk>/membership/<id>/addon-days/` | RUNTIME EVIDENCE | UI E2E add +3 days then remove on membership 33 |
