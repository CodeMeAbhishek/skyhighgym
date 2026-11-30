# Screen 34 — SHG Payments date filters ONLY

| Field | Value |
|---|---|
| App | SHG |
| Path | `/members/payments/` (`members:payment_list`) |
| Explored | 2026-11-27 (live `127.0.0.1:8000` + `payment_list.html` / `report_views.payment_list` / models) |
| Side | **SHG only** |

## Date filter controls (current)

| # | Visible label | Control | Query | Field filtered | Default |
|---|---|---|---|---|---|
| 1 | **From** | `<input type="date">` | `date_from` (alias `from`) | `PaymentHistory.payment_date` | Month start |
| 2 | **To** | `<input type="date">` | `date_to` (alias `to`) | `PaymentHistory.payment_date` | Today |

No separate Due Date or Invoice Date range controls.

### Other filters (not date)

| Control | Query | Notes |
|---|---|---|
| Method | `payment_method` | Cash/Card/UPI/… |
| Type | `payment_type` | GYM/PP/FREEZE/… |
| Go | submit | GET |
| KPI cards | `kpi=` | `revenue\|pending\|renewal\|due_paid` — preserves From/To/method/type |

## Table date columns

| Column | Source field |
|---|---|
| Date | `payment_date` |
| Invoice | `invoice_number` (not invoice date) |

No Due Date column on the hub table.

## Model fields available for mapping

| Model field | Purpose |
|---|---|
| `payment_date` | Current hub From/To axis |
| `invoice_date` | Nullable; set on admission/renew/forms |
| `rem_amount_due_date` | Remaining Amount Due Date from sale forms |
| `rem_amount` | Outstanding balance (pending KPI) |

## Empty / a11y (current)

- Empty table: “No payments in this range.” (+ KPI-specific variants)
- KPI cards: focus-visible + `prefers-reduced-motion`
- Filter form: standard Bootstrap labels; no Clear control (only Go)

## After Track 2 implement (2026-11-27)

- Fieldsets: **Due Date**, **Invoice Date**, **Payment date** (each From/To)
- Apply + Clear; table columns Invoice Date + Due Date added
- Query: `due_from`/`due_to`, `invoice_from`/`invoice_to`, `date_from`/`date_to` (+ GymOWl aliases)
