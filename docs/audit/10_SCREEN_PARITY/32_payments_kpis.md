# Screen 32 — Payments hub KPI cards

| Field | Value |
|---|---|
| GymOWl path | `/payment/list` (`payment_type=all\|balance\|renewal\|paiddue`) |
| SHG path | `/members/payments/` (`members:payment_list`) |
| Explored | 2026-11-27 |
| Status | Closed |

**Side inventories:** [`32_payments_kpis_GYMOWL_ONLY.md`](32_payments_kpis_GYMOWL_ONLY.md) · [`32_payments_kpis_SHG_ONLY.md`](32_payments_kpis_SHG_ONLY.md)

Related: deferred item on [`23_payments.md`](23_payments.md) — Revenue summary KPI cards.

## Gap matrix

| ID | Feature | GymOWl | SHG before | Action | Result |
|---|---|---|---|---|---|
| K01 | Total Revenue card | Yes — amount + `payment_type=all` | Total amount only (not labeled Revenue) | Add **Total Revenue** card = `Sum(amount)` over filter qs | **closed** |
| K02 | Total Pending Payment card | Yes — `payment_type=balance` | Missing | Add card = `Sum(rem_amount)` where `rem_amount>0` in same date/method/type base qs | **closed** |
| K03 | Total Renewal Payments card | Yes — `payment_type=renewal` | Missing | Add card = renewal-classified `Sum(amount)` (dashboard `has_prior` rule) | **closed** |
| K04 | Total Due Paid Payments card | Yes — `payment_type=paiddue` | Missing | Add card = `Sum(amount)` for balance-settlement rows (`notes` starts with `Balance payment`) in range | **closed** |
| K05 | Cards clickable → filter list | Yes via `payment_type` | No | Add `kpi=` query (`revenue\|pending\|renewal\|due_paid`); highlight active; preserve date/method/type | **closed** |
| K06 | All four amounts visible for current filters | Partial on GymOWl (active amount emphasized) | N/A | SHG shows **all four** amounts for current From/To + method/type | **closed** |
| K07 | Empty / zero states | Shows ₹ 0 / empty list | “No payments in this range.” | Keep empty table copy; KPIs show ₹0.00 and 0 counts | **closed** |
| K08 | Due Date / Invoice Date filters | Yes | Payment date From/To only | See [`34_payments_date_filters.md`](34_payments_date_filters.md) | **closed** (Track 2) |

## Formula differences (document, do not invent GymOWl SQL)

| KPI | GymOWl (inferred) | SHG implementation |
|---|---|---|
| Total Revenue | Sum Paid on `all` set | `Sum(PaymentHistory.amount)` for non-refund rows in From–To (+ method/type) |
| Total Pending | Sum Balance on DUE rows | `Sum(rem_amount)` where `rem_amount>0` on base qs (same date/method/type; **not** further narrowed by `kpi`) |
| Total Renewal | Sum Paid on renewal set | Same fresh/renewal rule as dashboard: linked period with a prior membership for that member |
| Total Due Paid | Sum Paid on `paiddue` set | Rows whose `notes` start with `Balance payment` (created by dues collect) |

## Post-implement verification

| ID | Result | Notes |
|---|---|---|
| K01 | **closed** | SHG card label + amount; GymOWl re-opened `/payment/list?payment_type=all` — Total Revenue still present |
| K02 | **closed** | Pending card + `?kpi=pending` list filter (1 open balance in MTD test data) |
| K03 | **closed** | Renewal card; list filter via `kpi=renewal` (0 in MTD — expected) |
| K04 | **closed** | Due Paid card; notes-prefix formula documented |
| K05 | **closed** | Active card `is-active` + `aria-current`; form preserves `kpi` |
| K06 | **closed** | All four amounts always shown for current From/To/method/type |
| K07 | **closed** | Empty range `2099-01` → ₹0.00 cards + “No payments in this range.” |
| K08 | **closed** | Ported in screen 34 — Due + Invoice (+ kept Payment date) |

## Ready for next screen?

- [x] Yes (Track C KPI polish)
