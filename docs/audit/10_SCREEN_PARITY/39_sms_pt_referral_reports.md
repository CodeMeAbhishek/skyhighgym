# Screen 39 — SMS / PT / Referral reports (parity note)

| Field | Value |
|---|---|
| GymOWl paths | `/report/sms-report`, `/report/pt-sales-report`, `/report/pt-commission-report`, `/report/referral-list` |
| SHG paths | `/members/reports/messages/`, `/members/reports/pt-sales/`, `/members/reports/referrals/` |
| Explored date | 2026-11-27 |
| Status | **Done** (commission deferred) |

**Side inventories:**

- GymOWl: [`39_sms_pt_referral_reports_GYMOWL_ONLY.md`](39_sms_pt_referral_reports_GYMOWL_ONLY.md)
- SHG: [`39_sms_pt_referral_reports_SHG_ONLY.md`](39_sms_pt_referral_reports_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| R01 | Reports nav: message / SMS log | SMS Report | Message send log | implement | **closed** |
| R02 | Date filter + search on message log | Yes | Yes (+ kind filter) | implement | **closed** |
| R03 | Carrier delivery status + remaining SMS balance | Delivered + Remaining SMS | No gateway data | defer | **deferred** |
| R04 | Message log CSV/Excel export | XLS absent on SMS | CSV + Excel | implement | **closed** |
| R05 | PT Sales report | Yes | Yes (PP periods + payments) | implement | **closed** |
| R06 | Trainer filter on PT Sales | Yes | Yes | implement | **closed** |
| R07 | PT sessions attended column | Yes | “—” (no session ledger) | partial | **partial** |
| R08 | PT Commission report | Yes | No commission field on Employee | defer | **deferred** |
| R09 | Referral report | Yes | Yes (rewards + referred_by) | implement | **closed** |
| R10 | Referral type / email | Type + email | Reward status + member email | map | **partial** |
| R11 | Client-friendly empty states | Weak | Explicit copy | implement | **closed** |
| R12 | Reports sidebar links | Yes | Three new links | add | **closed** |

## Implementation

- Queries: `message_send_log_rows`, `pt_sales_qs` / `pt_sales_row`, `referral_report_rows` in `members/utils/report_queries.py`
- Views: `message_send_log_report`, `pt_sales_report`, `referral_report` in `members/report_views.py`
- Templates: `members/templates/members/reports/{messages,pt_sales,referrals}.html`
- Routes: `members:report_messages`, `members:report_pt_sales`, `members:report_referrals`
- Nav: Reports ▾ in `templates/base.html`

## Data sources

| Report | Source |
|---|---|
| Message send log | `WhatsAppReminderLog` + `WhatsAppBirthdayLog` |
| PT Sales | `MemberMembership` (`program_type=PP`) + linked `PaymentHistory` / package rates; trainer via `trainer` / `assigned_trainer` |
| Referrals | `MemberReferralReward` by `applied_at`; linked `Member.referred_by` without reward via earliest membership start |

## Post-implement verification (2026-11-27)

Re-opened GymOWl SMS / PT / Referral (read-only) and SHG new hubs on `http://127.0.0.1:8000`.

| ID | Status | Notes |
|---|---|---|
| R01–R02, R04 | closed | `/members/reports/messages/?from=2026-11-01&to=2026-11-27` shows seeded WA rows; CSV 200 |
| R03 | deferred | No carrier SMS; status shown as Sent |
| R05–R06 | closed | `/members/reports/pt-sales/` lists PP sales incl. E2E PT Client; trainer filter present; CSV 200 |
| R07 | partial | Attended column “—” |
| R08 | deferred | No Employee.commission; no separate commission hub |
| R09–R12 | closed | `/members/reports/referrals/` shows E2E Referred ← E2E Referrer; CSV 200; nav links live |

### E2E matrix

| URL | Date filter | Rows / empty | CSV |
|---|---|---|---|
| `/members/reports/messages/?from=2026-11-01&to=2026-11-27` | Yes | Rows (seeded) | OK |
| `/members/reports/pt-sales/?from=2026-11-01&to=2026-11-27` | Yes | Rows (seeded + existing PP) | OK |
| `/members/reports/referrals/?from=2026-01-01&to=2026-11-27` | Yes | Rows (seeded reward) | OK |
