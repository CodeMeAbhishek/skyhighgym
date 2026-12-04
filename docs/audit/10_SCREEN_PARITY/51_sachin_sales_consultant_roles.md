# Sachin Pathare — GymOWl role → SHG (2026-12-04)

## GymOWl ONLY

Employee Emp ID `619713` — **SACHIN PATHARE** (`sachin1712@gmail.com`)

Assigned roles (`userRole` from `/employees/detail?id=619713`):

1. Receptionist
2. Sales consultant
3. Personal trainer

### REA / capture method

- Live Inertia pages: `/employees/access-control?role_name=Receptionist|Sales%20consultant|Personal%20trainer` (authenticated fetch; no Submit).
- SPA asset: `EmployeeAccessControl-*.js` — REA `analyze_javascript_application` on exported stub confirms routes `admin.employees.access-control` + `admin.employees.submit-permissions`.
- Cursor CDP `:9222` is **not** a Chrome DevTools target (`invalid_endpoint_response`); matrices taken from Inertia `data-page` props instead.
- Evidence (local, may contain role labels only): `docs/audit/imports/gymowl_access_control/sachin_role_permissions.json`

### Per-role selected permissions (source of truth)

| Role | Selected | Exact checks |
|------|----------|--------------|
| Receptionist | 1 / 121 | `members` only |
| Personal trainer | 1 / 121 | `attendance report` only |
| Sales consultant | 42 / 121 | dashboard (+followup/lead widgets), enquiries (+open/close/not interested/CNC/sale/schedule/report), followups (+done/edit/report), members (+attendance/birthday/anniversary), Member Profile renew/resale/upgrade/pay_balance/view invoice+attendance+health, membership package, payments (+pay_balance/view_invoice), workout card, Diet Plan+assign, Analytics, Biometric+add, reports (attendance/balance due/due membership/pt/sms), expired member report |

**Explicitly not selected on Sales consultant (notable):** Member Profile edit / freeze / transfer / addon; Enquiries.edit / send_sms; Employees.*; Expenses.*; Configuration; Gym Details; payment edit/extend/date change; sales report.

## SHG ONLY

Employee pk `32` — same email/phone.

**job_roles:** `sales_consultant`, `receptionist`, `personal_trainer`  
**RBAC:** Sales Consultant + Receptionist + Personal Trainer (union)

### Per-role SHG presets (force-synced from GymOWl capture)

| SHG Role | Permission JSON |
|----------|-----------------|
| Receptionist | `Member.view` only |
| Personal Trainer | `AttendanceRecord.view` only |
| Sales Consultant | Members view/add/renew/export; payments view/add/invoice/split/collect_dues/export; membership view/add/upgrade/export; packages view; diet/workout (`MemberPlan` view+change); Lead view/add/change/export/manage; attendance view; report-card view; coupon view; Employee/Expense all False. No edit_profile / freeze / transfer / addon / discount |

`force_sync_job_role_permissions()` overwrites these three after `ensure_*` backfills so sparse GymOWl roles stay sparse.

### Intentional SHG gaps vs GymOWl Sales consultant

- **Biometric / Analytics** nav remain owner/superuser-gated in SHG shell (no matching PermissionMatrix model yet).
- GymOWl verb-level enquiry SMS / CNC are covered by Lead `change`/`manage` coarse mapping.

## Post-implement verification

- [x] GymOWl per-role matrices read (no save)
- [x] REA SPA route evidence retained
- [x] SHG role JSON force-synced; Sachin UserRoles = three GymOWl roles
- [x] Effective: renew/upgrade/collect dues/Lead manage True; freeze/transfer/addon/discount/Employee/Expense False
