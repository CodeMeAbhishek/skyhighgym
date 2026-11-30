# Screen 30 — FY invoice series — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Paths | Invoice face `/members/<pk>/payment/<id>/invoice/`; Setting → Tax & Invoice `/members/tax-invoice-settings/` |
| Explored | 2026-11-27 |
| Side | **SHG only** |

## Allocation

| Item | Observed |
|------|----------|
| Allocator | `members.utils.invoice_series.allocate_invoice_number` via `next_invoice_number()` |
| Model | `InvoiceSeries` (`key`, `prefix` default `INV`, `next_number`) |
| Format today | `{prefix}-{NNNNNN}` e.g. `INV-000012` |
| Uniqueness | Partial unique on non-blank `PaymentHistory.invoice_number` |
| Reuse | Counter never decreases on payment delete |

## Invoice face

| Item | Observed |
|------|----------|
| Sample URL | `/members/2/payment/15/invoice/` |
| Title / Bill No | `INV-000012` (page title + Bill No. on document) |
| Source | `_build_invoice_context` prefers `payment.invoice_number`, else pk fallback |

## Tax & Invoice settings (`/members/tax-invoice-settings/`)

| Field | Present |
|-------|---------|
| GSTIN / SAC / Place of supply | Yes |
| Term & Conditions (All / GP / PP) | Yes |
| Template Size | Yes (A4 / A5 / Double A5) |
| **Invoice prefix** | **No** |
| **FY preview / next bill preview** | **No** |

## Tests

| Test | Asserts |
|------|---------|
| `members/tests/test_phase2_packages.py` | `invoice_number.startswith('INV-')`; sequence + no reuse after delete |
