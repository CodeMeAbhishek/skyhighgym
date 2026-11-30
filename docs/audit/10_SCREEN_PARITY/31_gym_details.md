# Screen 31 — Gym Details

| Field | Value |
|-------|-------|
| GymOWl | `/gym/details`, `/gym/edit-details` |
| SHG | `/members/gym-details/` (Setting → Gym Details) |
| Explored date | 2026-11-27 |
| Status | Closed (re-verified) |

**Side inventories:** [`31_gym_details_GYMOWL_ONLY.md`](31_gym_details_GYMOWL_ONLY.md) · [`31_gym_details_SHG_ONLY.md`](31_gym_details_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG (before) | Decision |
|----|---------|--------|--------------|----------|
| G01 | Setting → Gym Details nav | Yes | Missing | **implement** |
| G02 | View contact / address | Yes | Env only | **implement** DB + form |
| G03 | Edit contact / address | Yes | Env restart | **implement** |
| G04 | Logo upload / preview | Yes (file) | Static path only | **implement** optional media upload; keep static fallback |
| G05 | GST No. on same form | Yes (editable) | Tax & Invoice owns GSTIN | **implement** read-only GST + link (no second GST editor) |
| G06 | Gym name / short name on form | No (chrome only) | Env only | **implement** (invoice/brand need staff edit) |
| G07 | Branch / tagline | Not on this page | Env | **implement** light fields (useful for SHG brand) |
| G08 | Multi-branch / SMS units | Other gym admin routes | N/A | **defer** |

## Recommended build order

1. `GymProfileSettings` singleton + migration (seed from `.env`).
2. `brand_context()` prefers DB when present.
3. Staff page + Setting nav; GST read-only + Tax & Invoice link.
4. Re-verify vs GymOWl field set.

## Files likely touched

- `members/models.py`, migration `0045_*`
- `gym_manager/brand.py`
- `members/views.py`, `members/urls.py`
- `members/templates/members/gym_details_settings.html`
- `templates/base.html` (nav + logo_src)
- Invoice / ID card templates if logo_src needed

## Post-implement verification

Re-opened GymOWl `/gym/details` (Contact / Address / GST No. + Edit) and SHG `/members/gym-details/` (2026-11-27).

| ID | Feature | Result | Notes |
|----|---------|--------|-------|
| G01 | Nav | **closed** | Setting → Gym Details under Biometric |
| G02–G03 | Contact / address | **closed** | DB form; seeded from `.env` |
| G04 | Logo | **closed** | Preview + optional upload; static fallback intact |
| G05 | GST | **closed** | Read-only `24CBWPP4007K1Z8` + link to Tax & Invoice (no second editor) |
| G06–G07 | Name / short / branch / tagline | **closed** | Beyond GymOWl form (needed for SHG invoices/chrome) |

### Remaining / deferred

- Multi-branch, SMS balance (GymOWl adjacent admin).
- Track A invoice series / Track C payment KPIs untouched.
- GymOWl address text differs slightly from SHG seeded address (ops data, not a code gap).

### Ready for next screen?

- [x] Yes
