# Screen 32 — SHG Payments KPI cards ONLY

| Field | Value |
|---|---|
| App | SHG |
| Path | `/members/payments/` (`members:payment_list`) |
| Explored | 2026-11-27 (live `127.0.0.1:8000` + template/view source) |
| Side | **SHG only** |

## Page chrome (summary-relevant)

- Title: **Payments** + subtitle “Member payment ledger with filters and totals.”
- Link: Sales report
- Filters: **From** / **To** (payment date, default month-to-date), **Method**, **Type** (GYM/PP/FREEZE/UPGRADE/RESALE/TRANSFER), **Go**
- Table: Date, Member, Amount, Remaining, Method, Type, Invoice, View member
- Empty copy: “No payments in this range.”
- Pagination: 50/page

## Current summary cards (pre-Track C)

| Card | Source | Notes |
|---|---|---|
| **Payments** (count) | `sales_summary(qs).payment_count` | Count of non-refund payments in date/method/type filter |
| **Total amount** | `sales_summary(qs).total_amount` | `Sum(amount)` over same qs |

No Total Pending / Renewal / Due Paid cards. No clickable KPI filter tabs.

## Data hooks already available elsewhere in SHG

- Fresh vs renewal classification: dashboard (`members/views.py`) uses `Exists(prior membership before period.start_date)`; renewals = `period` set + `has_prior`
- Outstanding dues: `rem_amount__gt=0` on `PaymentHistory` (also Balance Due report)
- Due settlements: `record_balance_payment` creates rows with notes `Balance payment — cleared dues from payment dated …`

## Missing vs GymOWl KPI strip (pre-implement observation)

- No 4-card revenue KPI strip
- No `pending` / `renewal` / `due_paid` hub filters driven by cards
- Date axis is **payment_date**, not GymOWl Due Date / Invoice Date pair

## After Track C implement (2026-11-27)

- Four clickable KPI cards: Total Revenue / Total Pending Payment / Total Renewal Payments / Total Due Paid Payments
- Query `kpi=revenue|pending|renewal|due_paid` filters the table; card amounts always use From/To + method/type base qs
- Empty range: ₹0.00 on cards + contextual empty-row copy
