# Screen 34 — Payments dual date filters (K08)

| Field | Value |
|---|---|
| GymOWl path | `/payment/list` |
| SHG path | `/members/payments/` (`members:payment_list`) |
| Explored | 2026-11-27 |
| Status | Closed |
| Closes | Deferred **K08** from [`32_payments_kpis.md`](32_payments_kpis.md) |

**Side inventories:** [`34_payments_date_filters_GYMOWL_ONLY.md`](34_payments_date_filters_GYMOWL_ONLY.md) · [`34_payments_date_filters_SHG_ONLY.md`](34_payments_date_filters_SHG_ONLY.md)

## Gap matrix

| ID | Feature | GymOWl | SHG before | Action | Result |
|---|---|---|---|---|---|
| D01 | Due Date range filter | Yes — **Select Due Date** → `due_start_date` / `due_end_date` | Missing | Add Due Date From/To → `rem_amount_due_date` | **closed** |
| D02 | Invoice Date range filter | Yes — **Select Invoice Date** → `invoice_start_date` / `invoice_end_date` | Missing | Add Invoice Date From/To → `Coalesce(invoice_date, payment_date)` | **closed** |
| D03 | Dual axes combinable | Yes — both may be set; Apply merges | N/A | AND both ranges when set | **closed** |
| D04 | Payment Date filter | **No** on hub | From/To on `payment_date` (MTD default) | **Keep** Payment date From/To (SHG + Track C KPI continuity) | **kept** |
| D05 | Apply / Clear | Apply + Clear | Go only | Apply + Clear (`?clear=1` → MTD payment; clear due/invoice/method/type) | **closed** |
| D06 | KPI cards respect date axes | Cards follow Apply dates | Cards follow payment From/To | All date axes wired into `base_qs` / `payment_hub_kpis` | **closed** |
| D07 | `kpi=` deep links preserve dates | `payment_type` + dates | preserves payment dates only | Card + pager links include due/invoice/payment | **closed** |

## Field / formula mapping

| GymOWl UI / query | SHG field / query | Notes |
|---|---|---|
| Invoice Date / `invoice_start_date` + `invoice_end_date` | `invoice_from` + `invoice_to` on `Coalesce(invoice_date, payment_date)` | Null `invoice_date` falls back to `payment_date` so older rows still match |
| Due Date / `due_start_date` + `due_end_date` | `due_from` + `due_to` on `rem_amount_due_date` | GymOWl `payment_due_date_str`; SHG Remaining Amount Due Date. Rows with null due date excluded when Due range applied |
| (not on GymOWl hub) | `date_from` + `date_to` on `payment_date` | Retained as third axis; default MTD |
| Aliases accepted | `invoice_start_date` / `invoice_end_date`, `due_start_date` / `due_end_date` | GymOWl-compatible query names |

## Files changed

- `members/utils/report_queries.py` — optional date parsers; dual-axis filters in `sales_payments_qs`
- `members/report_views.py` — `payment_list` reads due/invoice (+ clear)
- `members/templates/members/payment_list.html` — Due / Invoice / Payment fieldsets; Apply/Clear; table Invoice Date + Due Date columns; KPI/pager qs

## Post-implement verification

| ID | Result | Notes |
|---|---|---|
| D01 | **closed** | `due_from/to=2026-01-01..12-31` → 1 payment ₹1500 (row with `rem_amount_due_date`) |
| D02 | **closed** | `invoice_from/to` Nov MTD with payment MTD → 11 payments; fields show filled |
| D03 | **closed** | Helpers AND axes; live URL can combine |
| D04 | **kept** | Payment date still default MTD after Clear |
| D05 | **closed** | `?clear=1` → Due/Invoice empty; payment 2026-11-01..27; revenue ₹28273.39 |
| D06 | **closed** | Due-filtered KPIs show ₹1500 / pending ₹100; empty 2099 → ₹0.00 |
| D07 | **closed** | Pending deep link keeps `invoice_from/to` + payment dates |

### Verify URLs (SHG)

- Default / Clear: `/members/payments/?clear=1&kpi=revenue`
- Invoice + payment: `/members/payments/?date_from=2026-11-01&date_to=2026-11-27&invoice_from=2026-11-01&invoice_to=2026-11-27&kpi=revenue`
- Due: `/members/payments/?date_from=2026-01-01&date_to=2026-12-31&due_from=2026-01-01&due_to=2026-12-31&kpi=revenue`
- Empty: `/members/payments/?date_from=2099-01-01&date_to=2099-01-31&kpi=revenue`

### GymOWl re-verify (read-only)

- `/payment/list?payment_type=all&invoice_start_date=01-11-2026&invoice_end_date=27-11-2026` — Total Revenue ₹169506; Due + Invoice pickers still present

## Deferred

- GymOWl calendar presets (Last Week / Last Months / This Year) — SHG uses native `type=date` pairs
- GymOWl Search (`number_name`) — already out of K08
- GymOWl-style single combined range display (`dd-MM-yyyy - dd-MM-yyyy`) — SHG From/To inputs
- Making Payment date optional/empty (GymOWl has no payment-date axis; SHG keeps MTD default)

## Ready for next screen?

- [x] Yes (Track 2 K08 closed)
