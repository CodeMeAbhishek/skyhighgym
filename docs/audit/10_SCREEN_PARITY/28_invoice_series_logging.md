# Invoice series + logging (2026-11-27)

## Bill / invoice numbers

| Rule | Implementation |
|------|----------------|
| Format | GymOWl-style `PREFIX/YYYY-YY/N` via `InvoiceSeries` (`allocate_invoice_number`; see screen 30). Legacy stored `INV-*` unchanged. |
| Atomic | `select_for_update` on series row |
| Never reuse | Counter only increments; deleting a payment does **not** free the number |
| Unique | DB constraint `ph_unique_invoice_number_nonzero` on non-blank `PaymentHistory.invoice_number` |
| Seed | First allocate seeds from highest existing issued number |

## Logs / sub-logs

| Layer | What |
|-------|------|
| `PaymentAuditLog` | create/update/delete; now keeps `invoice_number` + tax fields; **survives payment delete** (`SET_NULL` + `payment_ref`) |
| `AuditLog` | Transfer fee invoice #; payment delete with invoice #; invoice **VIEW** |
| `ActivityLog` | Transfer (fee bill #); payment delete; **Invoice Viewed** with bill_no |

## Invoice UI

Shared face: `members/_invoice_document.html` + `static/shg_invoice.css` (screen) / inlined in `invoice_email.html` (PDF/email). SHG brand accent, Bill from/to, GST/SAC/tax totals.
