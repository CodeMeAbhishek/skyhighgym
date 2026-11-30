# Screen 39 — SMS / PT / Referral reports (SHG ONLY)

| Field | Value |
|---|---|
| Explored date | 2026-11-27 |
| Base | `http://127.0.0.1:8000` |
| Status | Inventory complete; hubs implemented 2026-11-27 (see parity note) |

## Reports nav (current)

Path pattern: `/members/reports/*`

| Label | Path | Present |
|---|---|---|
| Balance Due Reports | `/members/reports/balance-due/` | Yes |
| Sales Reports | `/members/reports/sales/` | Yes |
| Expired Member Report | `/members/reports/expired/` | Yes |
| Members Report Card | `/members/reports/report-cards/` | Yes |
| Coupon Report | `/members/reports/coupons/` | Yes |
| Attendance Report | `/members/reports/attendance/` | Yes |
| SMS / WhatsApp send log | — | **MISSING** |
| PT Sales | — | **MISSING** (Sales can filter Type=PP only) |
| PT Commission | — | **MISSING** |
| Referral Reports | — | **MISSING** |

Shell pattern (Sales): title + subtitle, Excel/CSV export links, date From/To + filters + Go, KPI strip, table, pagination, empty/no-result via table body.

## Data sources available (no new gateway)

### WhatsApp / messaging
- `WhatsAppReminderLog` — member, membership, stage (30/15/0), `message_id`, `sent_at`
- `WhatsAppBirthdayLog` — member, year, `message_id`, `sent_at`
- No carrier SMS delivery status / prepaid SMS balance model
- No live SMS send UI in reports scope

### PT / Personal Programme
- `MemberMembership` with `program_type='PP'` / `membership_type='Personal Programme'`
- `trainer` / `assigned_trainer` → `Employee`
- `MembershipPackage.session_limit` (optional)
- `PaymentHistory` with `payment_type='PP'` (+ period FK)
- No per-session attendance ledger for PT packages
- `Employee` has **no** `commission` rate field

### Referral
- `Member.referred_by` → Member
- `MemberReferralReward` — referred_member, referrer, status, extensions JSON, notes, applied_at, applied_by

## Permissions pattern
- Payment reports: `_can_view_payment_reports` / `_can_export_payment_reports` in `report_views.py`
- Same pattern suitable for PT + referral + message log (Member / PaymentHistory view)

## Do not touch
- Due membership report page (other agent)
- Coupon OTP / coupon report
- Invoice templates
