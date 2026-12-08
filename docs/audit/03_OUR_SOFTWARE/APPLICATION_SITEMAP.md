# Our Application — Application Sitemap (Observed Scope)

## Audit boundary

This sitemap is based on the authorized local Comet session (`http://localhost:8000`) and a Django DEBUG 404 route list that appeared after a harmless GET to `/attendance/`. It is not a full repository route inventory and it does not establish authorization or backend behavior beyond the rendered views.

| ID | Module / navigation label | Observed path | Status | Evidence / notes |
|---|---|---|---|---|
| OUR-NAV-001 | Dashboard | `/dashboard/` | VISITED | Dashboard overview; biometric check-ins, unmapped-punch count/link, and Attendance link. |
| OUR-NAV-002 | Members Directory | `/members/` | VISITED | Search, filters, GP/PP status columns, list actions, add and bulk-email routes. |
| OUR-NAV-003 | Add Member | `/members/add/` | VISITED (view-only) | Registration, programme, member, referral, payment and GP fields observed; no save. |
| OUR-NAV-004 | Member detail | `/members/<id>/` | DISCOVERED | Row links observed; profiles not opened to avoid unnecessary personal-data review. |
| OUR-NAV-005 | Edit Member | `/members/<id>/edit/` | DISCOVERED | Links observed; no mutation view opened. |
| OUR-NAV-006 | Delete Member | `/members/<id>/delete/` | DISCOVERED | Links observed; deliberately not opened. |
| OUR-NAV-007 | Bulk Email | `/members/bulk-email/` | DISCOVERED | Link observed; not opened/invoked to prevent communications. |
| OUR-NAV-008 | Active Members | `/members/active/` | VISITED | Filtered list route; same table/filter surface. |
| OUR-NAV-009 | Due for Renewal | `/members/renewal/` | VISITED | Filtered list route; visible automatic-change selection control, semantics UNKNOWN. |
| OUR-NAV-010 | Expired Members | `/members/expired/` | VISITED | Empty state: no matches at observed time. |
| OUR-NAV-011 | Dues / Incomplete | `/members/incomplete/` | VISITED | Empty state: no matches at observed time. |
| OUR-NAV-012 | Attendance | `/members/attendance/` | VISITED | Biometric-only attendance declaration, date/search/status filters, punch listing. |
| OUR-NAV-013 | Unmapped Punches | `/members/punches/unmapped/` | VISITED | Mapping queue and mutation control visible; no action executed. |
| OUR-NAV-014 | CRM Dashboard | `/crm/` | VISITED | Lead summary / empty states; add-lead, all-leads, analytics and settings links discovered. |
| OUR-NAV-015 | CRM Leads | `/crm/leads/` | DISCOVERED | Link observed; not yet opened. |
| OUR-NAV-016 | CRM Add Lead | `/crm/leads/add/` | DISCOVERED | Link observed; not opened to avoid creating data. |
| OUR-NAV-017 | CRM Analytics | `/crm/analytics/` | DISCOVERED | Link observed; not yet opened. |
| OUR-NAV-018 | CRM Settings | `/crm/settings/` | DISCOVERED | Link observed; not opened because settings can be consequential. |
| OUR-NAV-019 | Health check | `/healthz` | DISCOVERED FROM DEBUG URLCONF | Not opened; no need for application audit at this phase. |
| OUR-NAV-020 | Attendance (incorrect path) | `/attendance/` | VISITED — 404 | Django DEBUG page showed route did not match. Correct observed path is `/members/attendance/`. |
| OUR-NAV-021 | Device/punch webhook | `/webhooks/punch/` | DISCOVERED FROM DEBUG URLCONF | Not invoked; externally supplied event endpoint. |
| OUR-NAV-022 | Resend webhook | `/webhooks/resend/` | DISCOVERED FROM DEBUG URLCONF | Not invoked; externally supplied event endpoint. |
| OUR-NAV-023 | Audit & Security | menu control (path not yet resolved) | DISCOVERED | Button visible in local navigation. Not opened yet. |

## Important observed local-app characteristics

- Dashboard displays “Today’s biometric check-ins”, mapped/unmapped states, verification method, and a terminal PIN field. **OBSERVED**
- `/members/attendance/` states: “Biometric only — Present/Absent comes from eSSL face punches (no manual marking).” **OBSERVED**
- `/members/punches/unmapped/` offers a device-PIN/member linking workflow. It was not used. **OBSERVED / intentional non-action**
- The add-member UI historically labeled phone as “unique — biometric PIN.” **OBSERVED (superseded 2026-12-06).** Door User ID = `client_id` = 10-digit mobile; surface Client ID / Door PIN explicitly (not Reg No).
- The local `/attendance/` URL returned a Django DEBUG 404, exposing a production-hardening issue: DEBUG must be disabled outside a controlled development environment. **OBSERVED / RECOMMENDATION**
