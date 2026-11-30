# Screen 33 — Tax Invoice face shell (Bill From/To + Payment log) — SHG ONLY

| Field | Value |
|-------|-------|
| App | Sky High Gym (SHG) |
| Path | `/members/<pk>/payment/<payment_pk>/invoice/` |
| Sample | `/members/29/payment/2/invoice/` — Bill No `INV-000001` |
| Explored | 2026-11-27 |
| Side | **SHG only** |
| Evidence | Live UI + DOM scrape. Screenshot `shg_invoice_face_before.png` (temp). Templates `_invoice_document.html`, `shg_invoice.css`. |

## Document chrome

| Block | Observed |
|-------|----------|
| Title | **TAX INVOICE** (when taxes stamped) / Invoice |
| Bill No | `INV-000001` (sample) |
| Payment type chip | e.g. Gym |
| Invoice date | `23/11/2026` |
| Masthead | Logo + gym name + address + GSTIN/contact line |
| Template | Shared `_invoice_document.html` (screen + email PDF) |

## Bill from (left party card)

| Order | Content |
|-------|---------|
| Label | **BILL FROM** (uppercase muted) |
| 1 | Gym name |
| 2 | Address |
| 3 | **GST NO** |
| 4 | **SAC** |
| 5 | **Place of supply** |
| 6 | **Phone** (with Phone: label) |

Soft card: grey background + border + radius.

## Bill to (right party card)

| Order | Content |
|-------|---------|
| Label | **BILL TO** |
| 1 | Member name |
| 2 | Firm (if set) |
| 3 | Client ID (if set) — missing on sample member |
| 4 | Phone (with Phone: label) |
| 5 | Client GSTIN (if set) |
| 6 | **Payment** green badge (mode) |
| 7 | **Program** label |
| 8 | **Period** start → end · duration |

## Line items table

| Columns | Sample |
|---------|--------|
| # · Particulars · SAC / HSN · Rate · Amount | Reg. No - A2 — GP · 999723 · ₹1,500 |

Not GymOWl plan columns (ID / Duration / Sessions / Start / End).

## Tax / totals (right totals table — no Payment log)

| Row | Sample |
|-----|--------|
| Taxable amount | ₹1,271.19 |
| CGST / SGST | ₹114.41 / ₹114.40 |
| Selected plans total / Grand total / Discount / Surcharge | Present |
| Paid amount (incl. GST) | ₹1,500 |

**Payment log section: absent.**

## Footer (already present — do not regress)

| Block | Status |
|-------|--------|
| Remarks | Present |
| Terms & conditions | Present (RULES AND CONDITIONS) |
| Authorized by / Member signature | Present |

## Context builder

`_build_invoice_context` already exposes: `show_taxes`, taxable/CGST/SGST, discount block, client_id/phone/firm/gstin, payment_mode, program/period, terms, authorized_by. No `payment_log` / `received_by` yet.
