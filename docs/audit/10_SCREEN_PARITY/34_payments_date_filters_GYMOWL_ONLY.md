# Screen 34 — GymOWl Payments dual date filters ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/payment/list` |
| Explored | 2026-11-27 (Cursor browser tab `ad4bdc` + PaymentList JS bundle — **read only**) |
| Side | **GymOWl only** |
| Evidence | Live a11y + react-datepicker UI; `PaymentList-BGB08Nh2.js`; live Apply URL |

## Date filter controls (complete inventory)

There are **two independent range pickers** on the payments hub. There is **no Payment Date filter** on this screen.

| # | Visible label / placeholder | Control type | Picker UX | Query params (after form Apply) | Display format |
|---|---|---|---|---|---|
| 1 | **Select Due Date** | `react-datepicker` range (`selectsRange`, `monthsShown: 2`) | Dual-month calendar; presets **Last Week**, **Last Months** (30d), **This Year**; picker **Cancel** / **Apply**; then toolbar **Apply** | `due_start_date`, `due_end_date` | `dd-MM-yyyy` (input shows `dd-MM-yyyy - dd-MM-yyyy`) |
| 2 | **Select Invoice Date** | Same component family | Same | `invoice_start_date`, `invoice_end_date` | Same |

### Toolbar actions (shared)

| Control | Behavior |
|---|---|
| **Apply** (toolbar) | Inertia `GET` `admin.payment.list` with current filter state (`payment_type` + any due/invoice date keys set) |
| **Clear** | Inertia `GET` with **only** `payment_type` (from current URL); clears date filters |
| **Search** | Separate `number_name` debounced search — not a date axis |

### Live Apply proof (Invoice Date)

After selecting Invoice Date `01-11-2026` → `27-11-2026`, picker Apply, then toolbar Apply:

```
/payment/list?payment_type=&invoice_start_date=01-11-2026&invoice_end_date=27-11-2026
```

### Not present on this screen

- **Payment Date** From/To (no payment-date range control on `/payment/list`)
- Single-date (non-range) pickers for Due / Invoice
- Mutual exclusivity: both Due and Invoice ranges can be set together in filter state (`handleChange` merges both axes)

## Table date columns (context for field mapping)

| Column header | Row field (JS) | Notes |
|---|---|---|
| Invoice Date | `invoice_date_str` | Always shown |
| Due Date | `payment_due_date_str` | Often empty on PAID rows; used for outstanding / extend-due flows |

## Related (not list filters)

- Row actions include **Change Invoice Date** / **Change Payment Date** modals (separate assets) — **not** inventored as hub filters; no mutations performed.

## JS source (filter keys)

From `PaymentList-*.js`:

- Due picker `handleChange` → `{ due_start_date, due_end_date }`
- Invoice picker `handleChange` → `{ invoice_start_date, invoice_end_date }`
- Toolbar Apply → `_.visit(..., { data: { ...filters } })`

## Safety

- Read-only: no save / delete / SMS / email / Change Invoice Date / Change Payment Date / Pay Balance.
