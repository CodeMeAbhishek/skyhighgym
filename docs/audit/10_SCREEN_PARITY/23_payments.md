# Screen 23 — Payments list

| Field | Value |
|---|---|
| GymOWl path | `/payment/list` |
| SHG path | `/members/payments/` (`members:payment_list`) |
| Explored date | 2026-11-24 |
| Status | Closed |

## SHG deliverable

- Dedicated hub listing `PaymentHistory` with date range, payment method, and type filters.
- Summary cards: payment count and total amount.
- Paginated table: date, member (link), amount, remaining, method, type, invoice, “View member” action.
- Sidebar **Payments** under Reports (with payment view permission).

## Post-implement verification

| ID | Feature | Result | Notes |
|---|---|---|---|
| P1 | List + filters | closed | Matches core GymOWl hub |
| P2 | Totals | closed | Count + sum via `sales_summary` |
| P3 | Sidebar nav | closed | Reports section |
| P4 | GymOWl re-verify | closed | Compared `/payment/list` vs `/members/payments/` — date filters, ledger, member links present; GymOwl row invoice menu / revenue KPI cards deeper — deferred polish |

### Remaining / deferred

- ~~Revenue summary KPI cards (Total Pending / Renewal / Due Paid) on payments hub.~~ → closed in [`32_payments_kpis.md`](32_payments_kpis.md)
- K08 Due Date / Invoice Date dual filters: closed in [`34_payments_date_filters.md`](34_payments_date_filters.md).

### Ready for next screen?

- [x] Yes