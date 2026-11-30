# Screen 31 — Gym Details — SHG ONLY

| Field | Value |
|-------|-------|
| App | Sky High Gym (SHG) |
| Paths | `/members/gym-details/` (Setting → Gym Details). Pre-implement: brand via `.env` only. |
| Explored | 2026-11-27 (pre + post implement) |
| Side | **SHG only** |

## Setting nav (staff) — post implement

| Item | Path | Notes |
|------|------|-------|
| Biometric | `/members/devices/` | Present |
| **Gym Details** | `/members/gym-details/` | **Present** — after Biometric |
| Enquiry analytics / settings | CRM | Present |
| Audit / Access / Security / Membership Settings | various | Present |
| **Tax & Invoice** | `/members/tax-invoice-settings/` | GSTIN, SAC, POS, T&Cs, template size, invoice prefix |

## Gym Details page fields

| Field | Source |
|-------|--------|
| Gym name / short name / branch | `GymProfileSettings` (seeded from `.env`) |
| Contact / address / tagline / accent | same |
| Logo | optional `ImageField`; else `GYM_LOGO_STATIC` via `gym.logo_src` |
| GST No. | Read-only from `GymTaxSettings` + link to Tax & Invoice |

## Brand resolution

`brand_context()` prefers `GymProfileSettings` when the singleton exists; tax fields still from `GymTaxSettings`.
