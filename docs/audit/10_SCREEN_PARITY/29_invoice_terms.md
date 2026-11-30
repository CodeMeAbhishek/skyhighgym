# Screen 29 — Invoice Terms & template size — gap matrix

| ID | Capability | GymOWl | SHG | Action |
|----|------------|--------|-----|--------|
| T01 | Term & Conditions editor | `/configurations` textarea + All/GP/PT radios | Setting → Tax & Invoice scopes + textareas | **closed** |
| T02 | Template Size | A4 / A5 / Double A5 | Same choices; print `@page` sizes | **closed** |
| T03 | T&Cs on invoice | Full RULES block | Printed from `GymTaxSettings` (~2400 chars seeded) | **closed** |
| T04 | Authorized by / Member signature | Yes under T&Cs | Footer row under T&Cs | **closed** |

**Side inventories:** [`29_invoice_terms_GYMOWL_ONLY.md`](29_invoice_terms_GYMOWL_ONLY.md) · [`29_invoice_terms_SHG_ONLY.md`](29_invoice_terms_SHG_ONLY.md)

## Post-implement verification (2026-11-27)

| Check | Result |
|-------|--------|
| GymOWl `/configurations` | All / General / Personal radios; Term & Conditions textarea; Template Size; Submit not clicked |
| SHG Tax & Invoice | Same scope radios, textarea panels, Template Size select A4/A5/Double A5 |
| SHG invoice `/members/2/payment/15/invoice/` | Terms & conditions + RULES 1–16; Authorized by / Member signature |

### Dimension E2E (settings → save → invoice measure)

| Template | Screen width | Copies | `@page` (inline) |
|----------|--------------|--------|------------------|
| A4 | **210mm** | 1 | `size: A4` |
| A5 | **148mm** | 1 | `size: A5` |
| Double A5 | **297mm** (landscape) | **2** side-by-side | `size: A4 landscape` |

Restored to **A4** after test. Print size is driven by inline `@page` in `invoice.html` (Chromium ignores named pages reliably).
