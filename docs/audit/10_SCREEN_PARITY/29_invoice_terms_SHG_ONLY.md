# Screen 29 — Invoice Terms & Conditions — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Paths | Setting → Tax & Invoice (`/members/tax-invoice-settings/`); invoice `/members/<pk>/payment/<id>/invoice/` |
| Explored | 2026-11-27 (post-implement) |
| Side | **SHG only** |

## Current

| Surface | Status |
|---------|--------|
| GSTIN / SAC / POS settings | Present |
| Term & Conditions editor | **Present** — All / General Training / Personal Training radios + textareas |
| Template size (A4 / A5 / Double A5) | **Present** — saved on `GymTaxSettings.template_size`; print CSS `@page` |
| Invoice T&Cs block + Authorized by / Member signature | **Present** under remarks/totals |

## Model

`GymTaxSettings`: `terms_all`, `terms_gp`, `terms_pp`, `template_size` (migration `0043_invoice_terms_template_size`). Default All text seeded from live GymOWl RULES AND CONDITIONS.
