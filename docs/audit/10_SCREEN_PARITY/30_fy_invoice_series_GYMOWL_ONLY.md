# Screen 30 — FY invoice series — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Paths | `/payment/invoice-detail?id=…`, `/payment/invoice-pdf?id=…`, payments list bill column |
| Explored | 2026-11-27 |
| Side | **GymOWl only** |
| Evidence | Prior same-day live UI + REA on invoice-detail `1505884` (`ev_b6f5d908…`); screenshot `docs/audit/02_EXISTING_SOFTWARE/SCREENSHOTS/gymowl_invoice_detail.png`; business-logic note `SHGF/2026-27/251`. Live re-open blocked (session → Admin Login). No save/edit/delete. |

## Bill / Invoice ID format

| Sample | Source |
|--------|--------|
| `SHGF/2026-27/300` | Tax Invoice face — Subin renew (`1505884`), Invoice Date `25-11-2026` |
| `SHGF/2026-27/251` | Tax Invoice face screenshot — Invoice Date `05-10-2026` |

Observed pattern:

```text
{PREFIX}/{YYYY}-{YY}/{N}
```

| Segment | Observed | Notes |
|---------|----------|-------|
| **PREFIX** | `SHGF` | Gym short code (Sky High Gym & Fitness). Not `INV`. No zero-pad on prefix. |
| **FY** | `2026-27` | Indian financial year **Apr–Mar**. Oct 2026 and Nov 2026 invoices both use `2026-27`. |
| **N** | `251`, `300` | Monotonic sequence **within FY**; **not** zero-padded to 6 digits. |
| Separators | `/` | Slash between all three segments (not hyphen after prefix). |

Face labels: **Invoice ID** and **Bill No** both show the same `SHGF/2026-27/N` string.

## Where numbers appear

| Surface | Observed |
|---------|----------|
| Tax Invoice document | Invoice ID + Bill No = `SHGF/2026-27/N` |
| Invoice Report / PDF | Same id in URL flow `invoice-pdf?id=` |
| Payments list | Bill / invoice column uses same series (prior inventory) |

## Settings / configuration for series

| Path | Invoice prefix / FY series UI |
|------|-------------------------------|
| `/configurations` | T&Cs + Template Size only (screen 29) — **no** bill-prefix editor observed |
| `/gym/details` | Contact / address / GST — **no** invoice series field observed |

Prefix appears product-/gym-derived (`SHGF`), not a Configuration textarea in the explored UI.

## Explicit non-goals

- No Generate invoice, Change Invoice Date, Delete payment, Email send, Submit on Configuration.
- No Gym Details Edit/Save.
- No probing of write APIs.
