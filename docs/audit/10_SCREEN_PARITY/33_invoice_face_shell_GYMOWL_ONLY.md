# Screen 33 — Tax Invoice face shell (Bill From/To + Payment log) — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Path | `/payment/invoice-detail?id=1505884` |
| Explored | 2026-11-27 |
| Side | **GymOWl only** |
| Evidence | Live UI (Cursor browser, read-only) + DOM scrape of invoice-detail. Screenshot `gymowl_invoice_face_1505884.png` (temp). Prior note `28_invoice_gst_GYMOWL_ONLY.md`. No save/edit/delete/email. |

## Entry

| Control | Location |
|---------|----------|
| **View Invoice** | Payments list row `more_vert` |
| Direct URL | `/payment/invoice-detail?id={paymentId}` |
| Generate & Print Invoice | Invoice Report toolbar → `/payment/invoice-pdf?id=` |

## Document chrome (sample Renew — Subin R S / id 1505884)

| Block | Observed |
|-------|----------|
| Title | **Tax Invoice** (top-right of face) |
| Bill No | `SHGF/2026-27/300` |
| Payment Type | Renew Payment |
| Invoice ID | `SHGF/2026-27/300` (same series as Bill No) |
| Invoice Date | `25-11-2026` |
| GST NO | `24CBWPP4007K1Z8` |
| SAC CODE | `999723` |
| Place of Supply | Gujarat |
| Logo | Gym logo top-left |

## Bill From (left column)

| Order | Content |
|-------|---------|
| Label | **Bill From** (accent/orange heading) |
| 1 | Gym legal/display name — **Skyhigh Gym and Fitness** (bold H2) |
| 2 | Full address (multi-line) — Iconic / Harni Sama Link Road / Vadodara / Gujarat / 390018 |
| 3 | Phone — `8511149051` (digits only, no “Phone:” prefix in body) |

GST NO / SAC / Place of Supply sit in the **header meta block** (left of Tax Invoice title), not inside the Bill From card.

## Bill To (right column)

| Order | Content |
|-------|---------|
| Label | **Bill To** (accent/orange heading) |
| 1 | Member name — **Subin R S** (bold H2) |
| 2 | `Client ID: --` (literal `--` when empty) |
| 3 | Phone — `9072335567` |

No firm / client GSTIN on this sample face.

## Plan table (above Payment log)

| Columns | Sample |
|---------|--------|
| ID · Plan Name · Duration · Sessions · Start Date · End Date · Plan Amount | `1414033` · GYM WORKOUT · 3 Months · 75 · 27-11-2026 · 26-02-27 · ₹7000.00 |

## Payment log

Section title: **Payment log** (H2). Bordered table under plan table.

| Column header (DOM) | Sample value | Notes |
|---------------------|--------------|-------|
| `#` | `1505884` | Payment / invoice-detail id |
| `Invoice/ Receipt No` | `SHGF/ 2026-27/ 300` | Spaces around `/` in display |
| `Amount` | `₹6666.66` | **Ex-GST taxable**; header text is literally **Amount** (not “Amount (Ex-GST)”) |
| `CGST` | `₹166.67` | Half of ~5% GST on inclusive paid |
| `SGST` | `₹166.67` | Same |
| `Amount Paid (Inclusive GST)` | `₹7000.00` | Inclusive total |
| `Payment Mode` | `Google Pay` | |
| `Payment Date` | `25-11-2026` | |
| `Received by` | `Admin` | Staff / role label |

Tax check: 6666.66 + 166.67 + 166.67 = 7000.00.

## Footer (kept for context; not Track-1 change targets)

| Block | Observed |
|-------|----------|
| Totals | Selected Plans Total · Grand Total · Discount · Surcharge(%) · Paid Amount |
| Comments | Free text (AXIS QR) |
| Terms & conditions | RULES AND CONDITIONS (long) |
| Signatures | Authorized by: gym name · Member signature: …… |

## Explicit non-goals

- No Edit gym, Change Invoice Date, Delete, email send, or PDF download mutation.
- Payments list date filters and biometric/device pages are out of scope for this track.
