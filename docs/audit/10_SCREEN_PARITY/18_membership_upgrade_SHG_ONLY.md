# Screen 18 — Membership Upgrade (SHG ONLY)

| Field | Value |
|---|---|
| Paths checked | `/members/<pk>/`, `/members/<pk>/membership/<id>/upgrade/`, `/dashboard/`, packages list, code |
| Explored date | 2026-11-27 (polish pass inventory) |
| Status | Core upgrade exists; polish gaps below |

## Member detail — lifecycle actions

- Membership row menu includes **Upgrade** → `/members/<pk>/membership/<membership_pk>/upgrade/`
- Dashboard sales card counts `payment_type=UPGRADE` in date range

## Upgrade form (current before polish)

| Area | SHG state |
|---|---|
| Existing plan + credit | Shown (prorated remaining paid) |
| Package picker | Grouped `<select>` only — **no category tabs** |
| Due math | `selected − credit`; amount paid prefilled |
| Discount / surcharge | **Missing** on upgrade form |
| Grace / extra days | **No** package field; **no** form field; end date = package duration from start only |
| Payment type | `UPGRADE` on PaymentHistory; invoice path works |
| Firm/GSTIN | Via `_sale_member_profile` |

## Packages catalog (SHG)

- Categories: General Training, Personal Training, Complete Fitness, Group Exercise, Transformation
- Active sample: Monthly/Quarterly/Annual GP + Monthly/Quarterly PP
- Fields: name, category, program_type, duration, rates, tax, sort — **no upgrade_grace_days yet**

## Closest patterns to reuse

| Pattern | Where |
|---|---|
| Coupon `discount_amount` on PaymentHistory | Renew / create sale |
| Invoice `surcharge_display` | Hardcoded `0.00` in generate_invoice context (template untouched) |
| Category tabs | Not yet a shared partial |

## Empty / gaps for this polish pass

- Category-tab package picker (U04)
- Discount + surcharge on upgrade; due = package − credit − discount + surcharge (U06)
- Package upgrade grace/extra days + form override that extends end date (U09)
