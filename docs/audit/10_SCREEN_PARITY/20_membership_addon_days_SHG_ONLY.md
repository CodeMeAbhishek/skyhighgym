# 20 — Membership Add-On Days (SHG ONLY)

Date: 2026-11-26  
Paths: `/members/32/` (Parity Tester), code under `members/`  
No GymOWl browsing in this pass.  
Status: Inventory complete → **implemented** (see `20_membership_addon_days.md`).

## Member detail — lifecycle actions present

Row actions: Edit, Delete, Convert, Transfer, Upgrade, Resale, Freeze, WhatsApp  

**Missing:** Add-On Days CTA. No Add On Days / remark columns in membership history table.

## Data model support

- `MemberMembership.add_on_days` (`PositiveIntegerField`, default 0) — used at **sale/renew/registration** when computing end date via `MembershipPackage.compute_end_date(..., add_on_days=)`. From 2026-12-12 that end date is inclusive (one day before the next period date), then add-on days are added. See `docs/MEMBERSHIP_END_DATE.md`.
- No `add_on_days_remark` field
- No dedicated post-sale add-on / remove-addon view or URL

## Closest existing flows (not Add-On Days)

| Flow | What it does | Why not Add-On Days |
|------|--------------|---------------------|
| Renew / Resale `add_on_days` field | Extra days baked into **new** period at sale time | Does not extend an **existing** active period without a new sale |
| Edit membership | Manual start/end edit (can change end date) | No add-on counter / Days|Months UX / no-charge intent |
| Upgrade | Changes package + payment | Different lifecycle; creates UPGRADE payment |

## Empty / MISSING surfaces

- No `/members/<pk>/membership/<id>/addon-days/` form
- No remove-addon action
- History table does not show current add-on days
