# Screen 32 — GymOWl Payments KPI cards ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/payment/list` |
| Default query | `?payment_type=all` |
| Explored | 2026-11-27 (REA CDP `9222`, authenticated Comet/Chrome — read only) |
| Side | **GymOWl only** |
| Evidence | Live a11y + screenshots; prior `docs/audit/02_EXISTING_SOFTWARE/SCREENSHOTS/gymowl_payments_list.png`; PAYMENTS module README |

## Page chrome (KPI-relevant)

- Title: **Payments**
- Horizontal row of **4 clickable summary cards** (wallet icon left; amount + label)
- Filters below cards: **Select Due Date**, **Select Invoice Date**, **Apply**, **Clear**, Search
- Table: Payments List (Client Id, Invoice Date, Name & Mob., Membership Price, Total, Discount, Paid, Balance, Status, Plan Type, Due Date, Actions)

## KPI cards inventory

Cards are **filter tabs**: clicking one navigates with `payment_type=…` and highlights that card (active = filled brand color, white text; inactive = light grey).

| # | Visible label | Query | Active amount observed (no date filter) | Role |
|---|---|---|---|---|
| 1 | **Total Revenue** | `payment_type=all` | ₹ 11048176 | Sum of collections for “all” ledger |
| 2 | **Total Pending Payment** | `payment_type=balance` | ₹ 132000 | Outstanding balances (DUE rows) |
| 3 | **Total Renewal Payments** | `payment_type=renewal` | ₹ 934501 | Renewal collections only |
| 4 | **Total Due Paid Payments** | `payment_type=paiddue` | ₹ 314501 | Amounts collected against prior dues |

### Accessibility / display notes

- Accessible name pattern for active card: `payments ₹ {amount} {Label}`
- Inactive cards’ accessible names omit the amount (amount may still paint in DOM; not relied on)
- Active card color: blue for `all`; warm/gold when another type is selected (observed on `renewal`)

### Inferred formulas (UI + list semantics — no server formula source opened)

| KPI | Inferred math | Confidence |
|---|---|---|
| Total Revenue | Sum of **Paid** (collections) over rows in the `all` payment set (scoped by Apply dates when set) | High for “sum of paid”; date field = invoice vs payment not proven |
| Total Pending Payment | Sum of **Balance** where Status = DUE / balance remaining | High |
| Total Renewal Payments | Sum of **Paid** for renewal-classified membership sales | Medium (classification rule not read from backend) |
| Total Due Paid Payments | Sum of **Paid** for payments that settle prior dues (`paiddue` set) | Medium |

### Related filter tabs (same `payment_type` axis)

Documented earlier in PAYMENTS README: `balance`, `renewal`, `paiddue` plus `all`. Cards are the visual entry to those filters.

## Not observed this pass

- Exact server-side SQL / API payload fields for the four totals
- Whether inactive cards always paint their totals while another card is active
- Behavior of Due Date vs Invoice Date Apply on each KPI (filters present; not exercised beyond default undated view)

## Safety

- No save / delete / SMS / email / Change Invoice Date / Change Payment Date
