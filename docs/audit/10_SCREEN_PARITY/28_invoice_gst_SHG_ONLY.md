# Screen 28 — Invoice / GST config — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Paths | `/members/<pk>/payment/<payment_pk>/invoice/`; brand via `.env` + `gym_manager.brand` |
| Explored | 2026-11-27 |
| Side | **SHG only** |

## Config sources

| Setting | Where |
|---------|-------|
| Gym name / address / contact / accent | `.env` → `GYM_*` → `brand_context()` |
| **GYM_GSTIN** | Was empty; set to gym GSTIN for invoice face |
| **GYM_SAC_CODE** | Default `999723` |
| **GYM_PLACE_OF_SUPPLY** | Default `Gujarat` |
| Package tax % | `MembershipPackage.tax_rate_percent` (default 18) → CGST/SGST via `tax_split` |
| Invoice number | `next_invoice_number()` → `INV-######` on `PaymentHistory.invoice_number` |

## Invoice document (after 2026-11-27 pass)

| Block | Observed |
|-------|----------|
| Header | Logo · name · address · **GSTIN + contact** · Tax Invoice title when taxes |
| Details | Bill To (name/phone/firm/client GSTIN) · Payment mode · Program \| Bill No (`invoice_number`) · Invoice Date · **GST NO / SAC / Place of Supply** · Period |
| Line table | Sr · Particulars · **SAC / HSN 999723** · Rate · Amount |
| Summary | Taxable · **CGST · SGST** · Selected plans total · Grand total · **Discount** (GymOWl-style: commercial + tax%×list; does not reduce Paid) · Surcharge · Paid amount |
| Footer | Thank you · Authorized signature |
| Actions | Back · Print · Send email · WhatsApp |

Still deferred vs GymOWl: Bill From card layout, payment log grid, FY `SHGF/YYYY-YY/N` numbering, T&Cs, discount/surcharge strip.

## Related

- Transfer fee invoice E2E already stamps `cgst_amount` / `sgst_amount` on `TRANSFER` payments.
