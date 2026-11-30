# Screen 13 — Coupon Management (SHG ONLY)

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Path | `/members/coupons/` |
| Related | `/members/reports/coupons/`; renew + add-payment + add-member payment coupon field |
| Explored | 2026-11-25 (after implement) |
| Side | **SHG only** |

## Nav

- Business Setting → **Coupon Management**
- Reports → **Coupon Report**

## Coupon Management hub

- Search, discount type, status, valid-until filters
- Table: code, description, type, value, valid until, status, uses (used/max), Edit / Activate|Deactivate / Delete
- Add / Edit form: code, description, flat|percentage, value, max uses, valid until, status
- **Export Catalog CSV** → email OTP gate → verify → `coupon-catalog.csv` (C06)

## Catalog export OTP (SHG)

| Step | Path / behaviour |
|---|---|
| Start | `/members/coupons/export/` — sends 6-digit OTP (TTL 5 min) |
| Recipients | `get_otp_emails()` (Excel OTP / admin emails), plus signed-in user email if set |
| Enter code | `/members/coupons/export/verify/` POST |
| Success | CSV download; `AuditLog` action `EXPORT` on `Coupon` |
| Invalid | Stays on form with client-friendly error |
| DEBUG | If email fails (or always as flash), OTP shown in UI + server log for local E2E |

## Apply

- **Add payment**: optional Coupon code — amount treated as pre-discount; discount stamped on payment
- **Renew (GP)**: optional Coupon code next to amount fields
- **Add member (wizard payment step)**: optional Coupon code on primary amount; stamped on initial payment

## Coupon Report

- Date range, search, type filter
- Columns: member, code, type, apply date, amount, discount, invoice
- CSV download
- KPIs: redemptions, total discount, amount collected
