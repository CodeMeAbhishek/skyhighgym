# Sachin Pathare — GymOWl role → SHG (2026-12-04)

## Goal

**Union**, not replace: GymOWl Access Control grants **plus** existing SHG role presets. Do not strip SHG extras that GymOWl never had.

## GymOWl ONLY

Employee Emp ID `619713` — **SACHIN PATHARE** (`sachin1712@gmail.com`)

Assigned roles (`userRole`): Receptionist + Sales consultant + Personal trainer

Verified live (browser Select Role, no Submit):

| Role | Selected | Exact checks |
|------|----------|--------------|
| Receptionist | 1 | `members` only (checked) |
| Personal trainer | 1 | `attendance report` only |
| Sales consultant | 42 | dashboard (+followup/lead), enquiries (+open/close/CNC/sale/schedule/report), followups (+done/edit/report), members (+attendance/birthday/anniversary), Member Profile renew/resale/upgrade/pay_balance/view invoice+attendance+health, membership package, payments (+pay_balance/view_invoice), workout card, Diet Plan+assign, Analytics, Biometric+add, reports (attendance/balance due/due membership/pt/sms), expired member report |

Evidence: `docs/audit/imports/gymowl_access_control/sachin_role_permissions.json`

## SHG ONLY

Employee pk `32` — same email. **job_roles:** sales_consultant + receptionist + personal_trainer

### Per-role presets (union)

| SHG Role | Source |
|----------|--------|
| Receptionist | **Prior SHG desk preset kept** (renew, payments add/invoice/split/collect_dues, membership add, Lead add, attendance, coupon) ∪ GymOWl `members` |
| Personal Trainer | **Prior SHG PT kept** (Member view, report card add/change, StaffShift) ∪ GymOWl attendance report |
| Sales Consultant | GymOWl desk-sales matrix (+ SHG change on Member/Membership where useful for desk flows); no freeze/transfer/addon/employees/expenses/discount |

Presets apply **on first create** only. `force_sync_job_role_permissions()` no longer runs on migrate/`ensure_*` (fix 2026-12-08) — owner Access Control ticks for **all** staff roles (incl. Receptionist / Sales / PT / Branch Manager) persist. Explicit force-sync is for restore/tests only.

## Post-implement verification

- [x] GymOWl Select Role checked for all three (Receptionist page shows only `members` checked)
- [x] SHG Receptionist renew/payments restored (not sparse)
- [x] SHG PT report-card restored
- [x] Effective Sachin: renew/upgrade/collect dues/Lead manage/report-card add True; freeze/Employee False
- [x] **SSOT gaps closed (2026-12-04):** removed `Member.view` fallbacks; JSON blocks stale PermissionMatrix; AC save syncs matrix; Lead sale/schedule/done/response/bulk_assign wired; `MemberMembership.add` on new/renew; `MemberPlan.change` for diet/workout assign; nav uses model-specific flags. Tests: `members.tests.test_rbac_ssot_gaps`
- [x] **No leftover Staff (2026-12-04):** `ensure_default_roles` no longer OR-unions generic Staff onto employees with job roles (was leaking freeze/discount). Live Sachin roles = Receptionist + Sales Consultant + Personal Trainer only; freeze/discount/addon/Employee/Expense = False; renew/upgrade/dues/Lead sale/schedule/MemberPlan.change/Attendance/ReportCard = True.
