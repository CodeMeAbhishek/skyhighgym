# Screen 28 — Tax Invoice / GST

| Field | Value |
|-------|-------|
| GymOWl | `/payment/invoice-detail`, `/gym/details` |
| SHG | `/members/<pk>/payment/<id>/invoice/` + `.env` brand |
| Date | 2026-11-27 |
| Status | **Partial ship** — critical GST face fields closed; full GymOWl shell deferred |

**Side inventories:** [`28_invoice_gst_GYMOWL_ONLY.md`](28_invoice_gst_GYMOWL_ONLY.md) · [`28_invoice_gst_SHG_ONLY.md`](28_invoice_gst_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG (before) | Decision |
|----|---------|--------|--------------|----------|
| I01 | Gym GSTIN on invoice | Yes | Env empty / weak | **implement** — set `GYM_GSTIN` + show **GST NO** |
| I02 | SAC 999723 | Yes | HSN `-` | **implement** — `GYM_SAC_CODE` + column |
| I03 | Place of Supply | Yes | No | **implement** — `GYM_PLACE_OF_SUPPLY` |
| I04 | CGST/SGST lines on face | Yes (payment log) | Stored but not shown | **implement** — summary rows when stamped |
| I05 | Prefer sequential invoice # | `SHGF/FY/N` | Display often used pk | **implement** — prefer `invoice_number` |
| I06 | Tax Invoice title + type | Yes | Generic | **implement** — title when taxes |
| I07 | Bill To phone / firm / client GSTIN | Partial | Name only | **implement** — light Bill To fields |
| I08 | Bill From card + payment log table | Yes | Header only | **defer** |
| I09 | FY bill format `SHGF/2026-27/N` | Yes | `INV-######` | **closed** → see [`30_fy_invoice_series.md`](30_fy_invoice_series.md) |
| I10 | Terms & conditions block | Yes | No | **defer** |
| I11 | Discount / surcharge strip | Yes | No | **defer** |
| UX | Double `*` on required labels | — | Transfer form | **closed** — span+`::after` clash |

## Post-implement verification

| ID | Result | Notes |
|----|--------|-------|
| I01–I07 | **closed** | Brand + `_build_invoice_context` + `invoice.html` |
| I08–I11 | **deferred** | Full tax-invoice shell / FY numbering / T&Cs |
| UX asterisks | **closed** | Transfer labels use `required-asterisk` class only (single `::after`) |
| REA | done | GymOWl invoice-detail id 1505884 inspected (`ev_b6f5d908…`) |
| E2E | **closed** | `/members/2/payment/12/invoice/` shows GSTIN, SAC, Place of Supply, CGST/SGST, Bill INV-000008 |

### Remaining / deferred

- GymOWl-identical Bill From/To layout, payment log grid, T&Cs, `SHGF/FY/` numbering, change invoice/payment date from payments list.
