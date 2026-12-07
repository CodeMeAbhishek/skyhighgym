# 53 — Configuration IA / SSOT (2026-12-05)

Slim Configuration to desk-staff allow/deny switches (owners always retain full ops via `gym_config_allows`). Deep settings live on their own pages.

## GymOWl

- Screen: `https://admin.gymowl.in/configurations`
- Inventory: Term & Conditions (+ All/GT/PT radios), Template Size, Attendance Followup days, Dashboard/Member/Sales/Employee/Biometric/Enquiry/Membership/Attendance/Referral checkbox groups, Submit
- Employee block (Data Hide / SMS / Email / Owner SMS / Email) — GymOWl-only; SHG does not copy
- Duplicate “Allow back date invoice” under Dashboard and Sales — SHG keeps one
- Happy Hours present on GymOWl; SHG has no pricing feature → hidden

## SHG

- Screen: `/members/gym-configuration/` (settings managers only)
- Keeps: member/membership allows, sales & desk allows, push-to-reader master, attendance follow-up days
- **Notifications card (2026-12-06):** Allow SMS / Allow Email / Allow Owner Email / Allow Login Alerts → masters for TextBee + email. Owner alerts = email only.
- **Notify SSOT (2026-12-06):** `members/utils/notify_gates.py` is the only decision layer for auto SMS/email/login (Config masters × Gym Details `notify_*`). Callers must not read flags ad hoc.
- Moved: terms → Tax & Invoice (`GymTaxSettings.terms_all`); freeze days/fee → Membership Settings; door automation → Door access (`/members/devices/`)
- Gym Details saves brand/notifications only (no flag wipe)
- Freeze allow SSOT = `MembershipSettings.allow_freeze_membership` (Config mirrors profile)

## Gaps closed

| Gap | Status |
|-----|--------|
| Gym Details POST wiped feature flags | closed |
| Freeze dual-flag (profile vs MembershipSettings) | closed — MembershipSettings SSOT + sync |
| Terms dual editor / wrong help | closed — Tax & Invoice only |
| Happy hours dead stub on Config | closed — removed from UI |
| Biometric automation on Config | closed — Door access card |
| `allow_delete_enquiry` UI-only | closed — `LeadDeleteView` gate |
| `auto_*` wiped when push unchecked | closed — Config no longer posts automation |
| Attendance search UI-only | closed — server ignores `?search=` when off |
| `attendance_followup_days` unused | closed — Attendance hub “Need follow-up” |
| Allow edit profile on Config | closed — restored as staff-gated Config switch + owner bypass (`gym_config_allows`) |

## Post-implement verification

- [x] Local Config shows Member / Sales / Door / Notifications / Attendance; no terms / happy hours / auto_* fields
- [x] Notifications masters (Allow SMS/Email/Owner Email) saved on Config POST; owner alerts email-only
- [x] Tax & Invoice edits `terms_all`; invoices use `terms_for_program`
- [x] Door access saves automation without clearing push master
- [x] `py -3 manage.py test members.tests.test_config_ssot members.tests.test_config_wiring` → OK
- [x] Pushed `5de5d0e` (IA + wiring) after earlier `fb27e0f` (SSOT)
- [x] CLAUDE.md + session note `54_session_2026-12-05.md` record full day

## Deferred

| Item | Reason |
|------|--------|
| Happy hours | No SHG happy-hours pricing yet |
| GymOWl Employee Data Hide | Deferred — not an auto email/SMS setting |
| GymOWl Employee SMS / Email / Owner SMS / Email | **closed** — Config Notifications masters + Gym Details `notify_*` fine gates + TextBee member pack |
| GymOWl All/GT/PT term templates on Config | SHG uses `terms_all` (+ optional `terms_gp`/`terms_pp` on model, not Config UI) |
