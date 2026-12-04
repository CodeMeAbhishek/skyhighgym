# 49 — Report filter parity (GymOWl vs SHG)

| Field | Value |
|---|---|
| Explored | 2026-12-04 |
| Scope | Filter controls on Reports ▾ screens |
| Safety | GymOWl read-only |

## GymOWl ONLY (filters)

| Report | Filters |
|---|---|
| Balance Due | Date from/to, Search, Apply/Clear, XLS, page size |
| Sales | Date from/to, Tax Type (With/Without GST), Membership Type (category), Sale Type, Trainer, Closed By, Handled By, Payment Mode, Search, Apply/Clear, XLS |
| Expired | Date from/to, “Expired Report” checkbox, Membership Type, Trainer, Closed By, Search, Apply/Clear, XLS |
| Due Membership | Date from/to, Without Resale, Exclude Upcoming, Membership Type, Trainer, Closed By, Search, Apply/Clear, XLS |
| Attendance | Date from/to, Absent/Present mode links, Search, Apply/Clear, XLS |
| SMS | Date from/to, Search, Apply/Clear |
| PT Sales | Date from/to, Trainer, Search, Apply/Clear, XLS (+ PT Commission link) |
| Referral | Search, Referral Type, Date, Apply/Clear, XLS |
| Coupon | Search, Coupon Type, Date, Apply/Clear |
| Report Card | Search (+ Add) |

## SHG ONLY (filters before this pass)

| Report | Filters |
|---|---|
| Balance Due | Search only |
| Sales | From/To, Method, Type (GYM/PP only), Search |
| Expired | Search only |
| Due Membership | End from/to, Without Resale, Exclude Upcoming, Search |
| Attendance | From/To, Status (present/absent), Search |
| Messages | From/To, Kind, Search |
| PT Sales | From/To, Trainer, Search |
| Referral | From/To, Reward status, Search |
| Coupon | From/To, Search, Discount type |
| Report Card | From/To, Search |

## Gaps → implement

| ID | Gap | Map on SHG | Status |
|---|---|---|---|
| RF01 | Balance Due date range | Filter dues by `payment_date` from/to | closed |
| RF02 | Sales Tax Type | `tax=with\|without` on CGST+SGST | closed |
| RF03 | Sales Membership Type | `category=` package category | closed |
| RF04 | Sales Sale Type | Expand Type to all `PAYMENT_TYPE_CHOICES` | closed |
| RF05 | Sales Trainer | `trainer=` on period trainer / assigned_trainer | closed |
| RF06 | Sales Closed By | `created_by=` exposed as Closed by | closed |
| RF07 | Due Membership Membership Type | `category=` | closed |
| RF08 | Due Membership Trainer | `trainer=` | closed |
| RF09 | Expired date range | `from`/`to` on `latest_past_end_any` | closed |
| RF10 | Expired Membership Type / Trainer | `category=` / `trainer=` | closed |

## Deferred

| Gap | Reason |
|---|---|
| Sales Handled By | No distinct handled-by field (Closed By = `created_by`) |
| Sales Fresh vs Renewal | No first-sale flag on PaymentHistory |
| Expired “Expired Report” checkbox | Unclear GymOWl semantics; SHG list is already expired-only |
| Due/Expired Closed By | No `created_by` on membership periods |
| Referral Type | SHG uses reward status; no parallel type enum |
| PT Commission report | Separate screen; out of this filter pass |

## Post-implement verification (2026-12-04)

| ID | Result | Notes |
|---|---|---|
| RF01 | closed | Balance Due form From/To; `balance_due_rows(date_from/to)` |
| RF02–RF06 | closed | Sales filters Tax / Membership type / Sale type / Trainer / Closed by |
| RF07–RF08 | closed | Due Membership category + trainer |
| RF09–RF10 | closed | Expired ended-from/to + category + trainer |
| Tests | `members.tests.test_phase4_reports` | New filter coverage added |

SHG after: Balance Due / Sales / Due Membership / Expired match GymOWl filter sets for agreed RF01–RF10. Attendance / Messages / PT / Referral / Coupon already had parity-equivalent controls.

Browser re-check (local `127.0.0.1:8000`, 2026-12-04): Sales shows Tax / Membership type / Sale type / Trainer / Closed by; Balance Due From/To; Due Membership Membership type + Trainer; Expired Ended from/to + Membership type + Trainer.
