# Screen 28 — Tax Invoice / GST config — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Paths | `/payment/invoice-detail?id=…`, `/payment/invoice-pdf?id=…`, `/gym/details` |
| Explored | 2026-11-27 |
| Side | **GymOWl only** |
| Evidence | Live UI + REA `inspect_web_page` on invoice-detail id `1505884` (`ev_b6f5d908…`); capture scenario `ev_c8c23571…`. No save/edit/delete. |

## Entry

| Control | Location |
|---------|----------|
| **View Invoice** | Payments list row `more_vert` |
| Generate & Print Invoice | Invoice Report toolbar → `invoice-pdf?id=` |
| Gym GST source | Setting → **Gym Details** (`/gym/details`) |

## Tax Invoice document (sample Renew — Subin R S / id 1505884)

| Block | Observed |
|-------|----------|
| Title | **Tax Invoice** |
| Bill No / Invoice ID | `SHGF/2026-27/300` |
| Payment Type | Renew Payment |
| Invoice Date | 25-11-2026 |
| **GST NO** | `24CBWPP4007K1Z8` |
| **SAC CODE** | `999723` |
| **Place of Supply** | Gujarat |
| Bill From | Gym name, address, phone `8511149051` |
| Bill To | Member name, Client ID, phone |
| Plan table | ID · Plan Name · Duration · Sessions · Start · End · Plan Amount |
| **Payment log** | Amount (ex-GST) · **CGST** · **SGST** · Amount Paid (Inclusive GST) · Mode · Date · Received by |
| Totals | Selected Plans Total · Grand Total · Discount · Surcharge · Paid Amount |
| Comments | Free text (e.g. AXIS QR) |
| Terms & conditions | Long RULES AND CONDITIONS (16 points) |
| Signatures | Authorized by gym · Member signature line |

Sample tax math (inclusive): paid ₹7000 → taxable ₹6666.66 + CGST ₹166.67 + SGST ₹166.67 (≈5% GST split).

## Discount vs GST (client question — re-checked 2026-11-27)

Payments list columns: **Membership Price · Total · Discount · Paid**.

| Sample | Price | Total/Paid | Discount | CGST+SGST (payment log) |
|--------|-------|------------|----------|-------------------------|
| Subin renew `1505884` | 7000 | 7000 | **350** (= 5%×7000) | 333.34 (inclusive 5% of paid) |
| Bhavin fresh `1503749` | 3000 | 3000 | **150** (= 5%×3000) | 142.86 |
| Kanhai (list) | 18000 | 12500 | **6400** (= (18000−12500) + 5%×18000) | — |

Observed formula for **Discount** line (invoice footer + payments list):

`Discount ≈ (Membership Price − charged Total) + (tax_rate% × Membership Price)`

- **CGST / SGST** live only in the **Payment log** (Amount ex-GST + CGST + SGST = Amount Paid Inclusive GST).
- Footer **Discount** is a separate number; it does **not** reduce **Paid Amount** (Paid stays = Total).
- When price = total, Discount collapses to **tax_rate% × price** (looks like “GST went into Discount”).
- Live Skyhigh GymOWl invoices use ~**5%** GST split on payment log (not 18%).

## Gym Details (`/gym/details`)

| Field | Value |
|-------|-------|
| Contact Number | 8511149051 |
| Gym Address | 2nd Floor, Shop No. 3, The Iconic, … |
| **GST No.** | 24CBWPP4007K1Z8 |

## Explicit non-goals

- No Edit gym, no Change Invoice Date, no Delete, no email send.
