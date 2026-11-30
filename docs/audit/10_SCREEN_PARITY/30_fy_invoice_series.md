# Screen 30 — FY invoice series (`PREFIX/YY-YY/N`)

| Field | Value |
|-------|-------|
| GymOWl | Invoice face Bill No / Invoice ID |
| SHG | `InvoiceSeries` + Tax & Invoice settings |
| Date | 2026-11-27 |
| Status | **Closed** (implements deferred I09 from screen 28) |

**Side inventories:** [`30_fy_invoice_series_GYMOWL_ONLY.md`](30_fy_invoice_series_GYMOWL_ONLY.md) · [`30_fy_invoice_series_SHG_ONLY.md`](30_fy_invoice_series_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG (before) | Decision |
|----|---------|--------|--------------|----------|
| S01 | Format `PREFIX/YYYY-YY/N` | `SHGF/2026-27/300` | `INV-000012` | **implement** |
| S02 | Indian FY Apr–Mar in middle segment | Yes (`2026-27` for Oct/Nov 2026) | None | **implement** |
| S03 | Sequence per FY, no 6-digit pad | Yes (`251`, `300`) | Global zero-padded | **implement** |
| S04 | Default prefix `SHGF` | Observed | `INV` | **implement** |
| S05 | Editable prefix in settings | Not in Config UI (gym-derived) | Missing | **implement** on Tax & Invoice (+ FY preview) |
| S06 | Existing stored numbers unchanged | — | `INV-*` already issued | **keep** — new issues only |
| S07 | Face prefers `payment.invoice_number` | Invoice ID = bill | Already prefers | **keep** |

## Out of scope (other tracks)

- Payments list KPI cards (Track C)
- Gym Details UI (Track B)

## Post-implement verification

| ID | Result | Notes |
|----|--------|-------|
| S01–S04 | **closed** | `allocate_invoice_number` → `SHGF/2026-27/N`; peeks `SHGF/2026-27/1` on empty FY series |
| S05 | **closed** | Tax & Invoice → Bill number series: prefix `SHGF`, preview `SHGF/2026-27/1` |
| S06 | **closed** | Legacy face `/members/2/payment/15/invoice/` still **INV-000012** |
| S07 | **closed** | Unchanged — face uses `payment.invoice_number` |
| GymOWl re-check | **closed** | Live invoice-detail `1505884` Bill No / Invoice ID = `SHGF/2026-27/300` (read-only) |
| Tests | **closed** | `PackageCreateMemberTests` + `test_invoice_number_sequence` green |

### Remaining / deferred

- No backfill of historical `INV-*` to FY format (intentional).
- GymOWl has no prefix editor in Configuration; SHG adds one for ops flexibility (parity-plus).
