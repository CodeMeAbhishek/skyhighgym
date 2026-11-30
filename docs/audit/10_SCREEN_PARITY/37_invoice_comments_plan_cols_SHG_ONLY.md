# Screen 37 — Invoice Comments + plan columns — SHG ONLY

| Field | Value |
|-------|-------|
| App | Sky High Gym (SHG) |
| Path | `/members/<pk>/payment/<payment_pk>/invoice/` |
| Samples | Multi: `/members/35/payment/18/invoice/` · Single: `/members/29/payment/2/invoice/` |
| Explored | 2026-11-27 (C07 Plan Name / Start Date / End Date) |
| Side | **SHG only** |
| Evidence | Live UI + CDP `.shg-inv__items` scrape + `PaymentInvoiceLine` rows. |

## Line items / plan table (post C07)

| Columns (L→R) | Sample (`payment/18`, 2 lines) |
|---------------|--------------------------------|
| `#` · **ID** · **Plan Name** · Particulars · Duration · **Start Date** · **End Date** · SAC / HSN · Rate · Amount | `1` · **`39`** · `Monthly General` · `Reg. No - A7` · `1 Month` · `27-11-2026` · `27-12-26` · `999723` · `₹1,500` · `₹1,500` |
| | `2` · **`40`** · `Monthly Personal Training` · `Reg. No - A7` · `1 Month` · `27-11-2026` · `27-12-26` · `999723` · `₹5,000` · `₹5,000` |

Single-plan sample (`payment/2`): ID **`27`** · Plan Name `Monthly General` · Start Date `23-11-2026` · End Date `23-12-26` · Particulars `Reg. No - A2`.

**ID** value: `PaymentInvoiceLine.period_id`, else `package_id`, else `—`.

**Plan Name**: `PaymentInvoiceLine.plan_name` (else `program_label`); Particulars no longer embeds the name.

**Sessions** column: present when any row has `session_limit`; hidden on these samples (all `—`).

## Comments + T&Cs

| Field | Observed |
|-------|----------|
| Comments | Free text from `PaymentHistory.notes` when not a system auto-note; below totals |
| Terms & conditions | Below Comments |
| Placement | Same DOM order as GymOWl |

## Explicit non-goals (this track)

- Upgrade / transfer / resale forms, dashboard, CRM, RegNoSeries.
- Dropping Particulars / SAC / Rate (SHG tax-invoice extras vs GymOWl Plan Amount only).
