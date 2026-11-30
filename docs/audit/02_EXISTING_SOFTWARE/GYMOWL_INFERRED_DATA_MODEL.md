# GymOWl — inferred data model (REA / API evidence)

| Field | Value |
|---|---|
| Date | 2026-11-26 |
| Side | **GymOWl only** |
| Method | REA CDP `inspect_web_page` + same-origin read-only JSON probes on `admin.gymowl.in`; route dump `GYMOWL_BACKEND_API_ROUTES.json` |
| Safety | No save/delete/SMS; no cookies/tokens/PII values retained |

## Hard limit (read this first)

REA **cannot** open GymOWl’s MySQL/Postgres catalog. There is **no** live `INFORMATION_SCHEMA`, migration dump, or FK DDL from the server.

What follows is an **inferred domain model** from:

1. Laravel-style admin API surface (Sanctum + named routes)
2. JSON response **shapes** (keys + types only)
3. Soft-delete / pivot patterns visible in payloads
4. Prior form inventories (sale / enquiry)

Treat table names as **likely Eloquent models**, not proven physical DDL. Constraints marked **observed** vs **inferred**.

---

## Stack signals

| Signal | Evidence |
|---|---|
| Backend | Laravel (routes: `sanctum/csrf-cookie`, `_ignition/*`, Spatie-style `roles` + `pivot.model_id/model_type/role_id`) |
| Tenancy | `gym_id`, `master_gym_id`, query params `auth_gym_id`, `auth_user_id` |
| Soft delete | `deleted_at` on member/user rows |
| Identity | Numeric `id` PKs (not UUID) |

---

## Core entities (inferred)

### 1. `gyms` (tenant / branch)

| Field (observed/API) | Notes |
|---|---|
| `id` | PK; appears as `gym_id` / `auth_gym_id` |
| open/close times | `gym_open_time[]`, `gym_close_time[]` from `/gym/get-gym-detail` |
| branches | `/gym/branch-list` → `{ branches, gym }` |
| packages | gym package CRUD under `/gyms/*` |

**Relations:** 1 gym → many users/members, plans, payments, devices, expenses.

**Constraints (inferred):** most child rows scoped by `gym_id`; admin can switch gym (`master/change-gym`).

---

### 2. `users` (members **and** staff share one table)

Member list `/members/get-members-list` returns rows that look like a unified `users` model:

| Field | Type-ish | Notes |
|---|---|---|
| `id` | number | PK |
| `gym_id`, `master_gym_id` | number | tenant |
| `name`, `email`, `mobile_number` | string | identity |
| `gender`, `birth_date`, `aniversary_date`, `marital_status` | mixed | profile |
| `address`, `city`, `state`, `country` | mixed | address |
| `client_id` | null/string | external/client code |
| `emergency_contact_person`, `emergency_contact_number` | null/string | |
| `firm_*`, `aadhar*`, `is_vaccinated`, `vaccine_file` | mixed | GST / docs |
| `emp_type`, `emp_code`, `commission`, `trainer_type_id` | mixed | staff/trainer flags on same table |
| `is_active`, `is_approved`, `is_primary_admin`, `is_super_admin` | number | flags |
| `is_essl_blocked`, `device_token` | mixed | biometric / push |
| `menuroles`, `user_role_id` | mixed | RBAC |
| `roles[]` | Spatie | `roles.pivot.{model_id, model_type, role_id}` |
| `created_at`, `updated_at`, `deleted_at` | datetime | soft deletes |
| `created_by`, `updated_by` | number | audit FKs → users |

Detail reshape `/members/get-member-detail`: `firstName`, `lastName`, `mobileNumber`, etc. (camelCase DTO over same store).

Employee detail `/employees/detail` overlaps the same field family (`firstName`, `emp_type`, `trainer_*`).

**Relations**

- `users.gym_id` → `gyms.id`
- `users.created_by` / `updated_by` → `users.id`
- `model_has_roles` (Spatie): `model_id` → `users.id`, `role_id` → `roles.id`

**Constraints (observed)**

- Soft delete via `deleted_at`
- Role assignment via polymorphic pivot (`model_type` + `model_id`)
- Gym scoping via `gym_id` (not proven UNIQUE on mobile in API; UI treats mobile as key identity)

---

### 3. `roles` / permissions (Spatie)

| Field | Notes |
|---|---|
| `id`, `name`, `guard_name` | standard Spatie |
| timestamps | yes |

**Relations:** many-to-many with users; access-control UI under `/employees/access-control`.

---

### 4. Membership plans (`membership_plans` / packages)

Routes: `/membership-plan/*`. Sale UI has multi-category tabs (GT / PT / Group / Transformation / …).

**Inferred fields (from sale forms + analytics):** name, duration, amount, tax split, category/plan_type, status, gym_id.

**Relations:** 1 plan → many memberships / sale lines.

---

### 5. Memberships (sold plans on a member)

From `/members/get-memberships-payment-history-list`:

| Field | Type-ish |
|---|---|
| `id` | number (membership / sale line id) |
| `name` | plan name |
| `start_date`, `end_date`, `start_date_1` | dates |
| `duration`, `sessions` | string |
| `add_on_days` | number |
| `assigned_trainer`, `assigned_trainer_id` | trainer user FK |
| `is_due_amount`, `is_freezed` | boolean |

Related ops (routes): freeze / unfreeze / upgrade / transfer / addon days / delete membership / group membership parent-child.

**Relations**

- membership → `users.id` (member)
- membership → plan
- `assigned_trainer_id` → `users.id` (trainer)
- optional group parent membership (delete-group-parent-membership)

**Constraints (inferred)**

- Freeze rules configurable: `minimum_freeze_days`, `maximum_freeze_days`, `freeze_frequency` (`/master/get-configuration-detail`)
- Due flag derived (`/membership/is_due`)

---

### 6. Payments / invoices / payment logs

Routes under `/payment/*`. Observed payment log row:

| Field | Type-ish |
|---|---|
| `id` | number |
| `invoice_no` | string |
| `amount_paid` | string |
| `payment_date` | string |
| `payment_mode` | string |
| `received_by` | string |

Sale shell fields (forms): invoice date, payment date, CGST/SGST, coupon, remaining amount + due date, generate invoice, modes Online/Wallet/Cheque/Cash/Other + card/UPI detail.

**Relations**

- payment/invoice → member (`users`)
- payment → membership / sale
- payment log lines → invoice (1 invoice → many partial payments)

**Constraints (inferred):** due-payment + extend-due-date; invoice/payment dates editable; soft business rules rather than DB CHECK observed.

---

### 7. Enquiry / leads

Routes `/enquiry/*`. Lead types from `/master/get-lead-type` → `{ label, value }`.

Form inventory: gym services, lead type, trial start/end, marital, occupation, health, referral, follow-up type + convertibility.

**Relations:** enquiry → gym; optional convert → member/sale (`enquiry/sale`, `enquiry/resale`); assign trainer.

---

### 8. Follow-ups

Routes `/follow-up/*` + member follow-up list. Dashboard follow-ups join membership renewal + enquiry follow-ups.

**Relations:** follow-up → member and/or enquiry; status Hot/Warm/…; done flag.

---

### 9. Attendance

`/members/get-attendance` → `{ present, absent, present_dates[] }`. Reports: present/absent CSVs, 7-day attendance, live members. ESSL device ops: add/block/unblock/enroll/fingerprint on members.

**Relations:** attendance events → user + device (ESSL); PIN often mobile.

---

### 10. Biometric devices

Routes `/biometric/*` (+ gym bulk ESSL push). List is HTML shell; device entity implied by create-update/delete.

**Relations:** device → gym; member enroll on device.

---

### 11. Employees / trainers

Same `users` store with `emp_type` / trainer flags. Trainer picklists: `/employees/trainer-list` → `{ label, value }`.

**Relations:** trainer → many memberships (`assigned_trainer_id`); permissions via roles.

---

### 12. Expenses

`/expenses/details` shape:

| Field | Type-ish |
|---|---|
| `id`, `gym_id` | number |
| `expense_type`, `description` | string |
| `expense_amount` | number |
| `expense_date` | string |
| `payment_mode` | null/string |
| `staff_name` | number (likely staff user id) |
| `child_id` | null |
| `created_by`, `updated_by` | number |
| timestamps | yes |

---

### 13. Coupons

CRUD `/coupon/*` + apply/remove on sale.

**Relations:** coupon → gym; redemption → payment/sale.

---

### 14. Diet / workout plans

`/diet/detail` minimal `{ id, name }`. `/workout/detail` day-keyed exercise arrays (`mon_exe_id[]`, reps/sets/weight, category ids). Assign to members; public/private lists.

**Relations:** plan → exercises/categories; assignment → member.

---

### 15. Trials / slots / group classes

Parallel slot-like resources: `/trial/*`, `/slots/*`, `/group-classes/*` with create/view/status/member-list/interest.

**Relations:** slot/class → gym; bookings → members/enquiries.

---

### 16. Configuration

`/configurations` + `/master/get-configuration-detail` (freeze policy). Gym details edit under `/gym/details`.

---

## Relationship diagram (inferred)

```mermaid
erDiagram
  GYMS ||--o{ USERS : gym_id
  GYMS ||--o{ MEMBERSHIP_PLANS : owns
  GYMS ||--o{ EXPENSES : owns
  GYMS ||--o{ DEVICES : owns
  GYMS ||--o{ COUPONS : owns
  GYMS ||--o{ ENQUIRIES : owns

  USERS ||--o{ MEMBERSHIPS : member
  USERS ||--o{ MEMBERSHIPS : trainer
  USERS ||--o{ PAYMENTS : payer
  USERS ||--o{ FOLLOW_UPS : subject
  USERS ||--o{ ATTENDANCE : punches
  USERS ||--o{ EXPENSES : staff
  USERS }o--o{ ROLES : model_has_roles

  MEMBERSHIP_PLANS ||--o{ MEMBERSHIPS : plan
  MEMBERSHIPS ||--o{ PAYMENTS : billed_as
  PAYMENTS ||--o{ PAYMENT_LOGS : installments
  COUPONS ||--o{ PAYMENTS : applied_to

  ENQUIRIES ||--o{ FOLLOW_UPS : schedule
  ENQUIRIES ||--o| USERS : converts_to

  DEVICES ||--o{ ATTENDANCE : terminal
  WORKOUT_PLANS }o--o{ USERS : assigned
  DIET_PLANS }o--o{ USERS : assigned
```

---

## Constraints summary

| Kind | What we can say |
|---|---|
| **Observed** | Soft deletes (`deleted_at`); Spatie role pivot; gym scoping fields; numeric PKs; freeze config keys exist |
| **Inferred** | FK-like `gym_id`, `assigned_trainer_id`, `created_by`; 1:N membership→payments; enquiry→member conversion |
| **Not observed** | Exact UNIQUE/CHECK/ON DELETE DDL; nullability beyond JSON nulls; DB indexes; cascade rules |
| **UI-required ≠ DB NOT NULL** | Sale/enquiry asterisks are application validation |

---

## Evidence pointers

| Source | Path / note |
|---|---|
| Route dump | `docs/audit/02_EXISTING_SOFTWARE/GYMOWL_BACKEND_API_ROUTES.json` |
| Form field inventory | `docs/audit/10_SCREEN_PARITY/15_admission_renew_lead_forms_GYMOWL_ONLY.md` |
| REA page inspect | CDP `9222` `inspect_web_page` (2026-11-26); network shapes empty on that attach window |
| Live JSON shapes | Same-origin GET probes: members list/detail, memberships, payment-log, expenses, workout/diet detail, config, trainers |

---

## True DDL hunt (2026-11-26) — result: **not available via SPA**

Probed read-only (no `.env` / `.git` / SQL file guessing):

| Target | Result |
|---|---|
| OpenAPI / Swagger / `/api/docs` / GraphQL | **404** |
| Laravel Telescope / Horizon | **404** |
| Ignition health-check | **404** |
| Vite `/build/manifest.json` | **200** (frontend chunks only; no migrations) |
| Bundled JS for `Schema::create`, `$table`, `fillable`, Eloquent relations | **Not present** (React admin only) |

**Conclusion:** GymOWl does not expose physical DDL through the admin SPA. REA can keep refining **DTOs / app validation**, not `CREATE TABLE` / FK / UNIQUE / CHECK.

### What we need from GymOWl ops (any one)

1. Laravel `database/migrations/**` tree, or  
2. `mysqldump --no-data` / `pg_dump -s` for the gym tenant DB, or  
3. Schema export from their DBA (tables + indexes + FKs)

Drop that under `docs/audit/02_EXISTING_SOFTWARE/gymowl_schema/` (no data rows / no PII) and we can replace this inferred model with proven DDL.

---

## App-layer DTO refinement (not DDL)

### Biometric device create fields
`device_serial_no`, `device_type`, `device_model_no`, `device_name` (+ `gym_id` on list)

### Enquiry create field names (SPA)
`first_name`, `last_name`, `mobile_number`, `email`, `landline_number`, `gender`, `married`, `dob`, `anniversary_date`, `address`, `occupation`, `work_profile`, `company_name`, `emergency_contact_person`, `emergency_contact_no`, `commitment_date`, `heard_from`, `currently_exercising`, `current_activity`, `dropout_reasons`, `any_health_challenges`, `health_challenges`, `fitness_goal_list`, `interested_in`, `book_a_trial`, `trial_date`, `trial_date_1`, `handled_by_id`, `lead_type_list`, `personality_list`, `referral_id`, `budget`, `remark`

UI-required (*): First/Last name, Mobile, Gender, Gym Services, Trial start/end, Lead Type

### Fresh / Renew / Resale payload field names
Identity/docs: `client_id`, `email`, `emg_cont_person`, `emg_cont_number`, `aadharNo`, `gstNo`, `firm_*`, `is_vaccination`, `covid_card`, `is_adhaar`, `adhaar_card`, `referral_id`  
Plans: `gt_plan_id`, `pt_plan_id`, `fitness_plan_id`, `trans_plan_id`, `trainer_id`, `start_date`  
Money: `invoice_date`, `payment_date`, `payment_mode`, `payment_done_via`, `bank_name`, `transaction_id`, `card_type`, `approve_code`, `mob_upi_aadhar` / `mob_UPI_Aadhar`, `cheque_no`, `final_discount`, `coupon_discount`, `reverse_price`, `sur_charge`, `is_tax`, `tax_per`, `paid_amount`, `due_date`, `todo_comment`

FK-ish ids seen in sale/payment UI: `member_id`, `payment_id`, `trainer_id`, `referral_id`, `membership_id`, `invoice_id`, `gym_id`

These are **request DTO keys** (application constraints), not proven DB column nullability.
