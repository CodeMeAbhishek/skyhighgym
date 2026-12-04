# Sachin Pathare — GymOWl role → SHG (2026-12-04)

## GymOWl ONLY

Employee Emp ID `619713` — **SACHIN PATHARE** (`sachin1712@gmail.com`, mobile `9924593159`)

Assigned roles (`userRole` from `/employees/detail?id=619713`):

1. Receptionist
2. Sales consultant
3. Personal trainer

Activities: Personal Training, General Training

Access Control (`/employees/access-control?role_name=…`) selected permissions:

| Role | Selected count | Notes |
|------|----------------|-------|
| Receptionist | 1 | `members` only |
| Personal trainer | 1 | `attendance report` only |
| Sales consultant | 42 | Desk sales bulk (union of all three) |

Sales consultant checked capabilities (union source of truth):

- Dashboard (+ followup list, lead type)
- Enquiries (+ open/close/not interested/call not connected/sale/schedule/report)
- Followups (+ done, edit response, generate report)
- Members (+ attendance / birthday / anniversary views)
- Member Profile: renew, resale, upgrade, pay balance, view invoice / attendance / health assessment
- Membership package (view)
- Payments (+ pay balance, view invoice)
- Members workout card
- Diet Plan (+ Assign)
- Analytics
- Reports: attendance, balance due, due membership, pt, sms
- Biometric (+ Add)
- Expired member report

Not granted on Sales consultant: employees, expenses, configuration, gym details, sales report parent alone, membership freeze/transfer (not in Member Profile list), enquiry Edit.

## SHG ONLY

Employee pk `32` — same email/phone.

**Before:** `job_roles` = branch_manager + personal_trainer + general_trainer → RBAC Branch Manager / Personal Trainer / General Trainer / Staff (over-privileged vs GymOWl).

**After:**

- `job_roles` = `sales_consultant`, `receptionist`, `personal_trainer`
- `activities` = `Personal Training, General Training`
- RBAC UserRoles = Sales Consultant, Receptionist, Personal Trainer

New SHG job role + RBAC preset **Sales Consultant** mirrors GymOWl desk-sales matrix (members/payments/leads/upgrade/renew/collect dues/packages/diet plan change/reports export; no employees/expenses/addon/freeze/transfer/discount).

## Post-implement verification

- [x] GymOWl role list + Access Control matrices read (no save on GymOWl)
- [x] SHG employee roles updated on shared DB
- [x] Effective SHG perms: renew/upgrade/collect dues/Lead manage True; freeze/transfer/addon/discount/Employee/Expense False
- [x] Access Control UI lists Sales Consultant tab
