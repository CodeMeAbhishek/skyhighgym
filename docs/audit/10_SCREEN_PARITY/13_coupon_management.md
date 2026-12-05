# Screen 13 — Coupon Management (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/coupon/coupon-list` (+ `/report/coupon-report`, apply APIs) |
| SHG path | `/members/coupons/` · apply on renew/add-payment/add-member · `/members/reports/coupons/` |
| Explored date | 2026-11-25 |
| Status | **Done** — Phases 1–3 + C06 OTP catalog export |

**Side inventories:**

- GymOWl: [`13_coupon_management_GYMOWL_ONLY.md`](13_coupon_management_GYMOWL_ONLY.md)
- SHG: [`13_coupon_management_SHG_ONLY.md`](13_coupon_management_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| C01 | Business Setting → Coupon Management | Yes | Yes | implement | **closed** |
| C02 | List + search / type / status / date | Yes | Yes | implement | **closed** |
| C03 | Add / Edit coupon | Yes | Yes | implement | **closed** |
| C04 | Activate / Deactivate / Expired | Yes | Yes | implement | **closed** |
| C05 | Delete coupon | Yes | Yes | implement | **closed** |
| C06 | Export catalog CSV (OTP) | Yes | Yes | implement | **closed** |
| C07 | Apply on renew / add payment | Yes | Yes | implement | **closed** |
| C08 | Remove before save | Yes | Clear field / omit code | implement | **closed** |
| C09 | Persist on payment | Yes | `coupon` / `coupon_code` / `discount_amount` | implement | **closed** |
| C10 | Reports → Coupon Report | Yes | Yes | implement | **closed** |
| C11 | Report CSV | Yes (XLS) | CSV | implement | **closed** |

## Implementation

- Model: `Coupon` + `PaymentHistory` coupon fields (`members/migrations/0032_coupon_and_payment_discount.py`)
- Helpers: `members/utils/coupons.py`
- Views: `members/coupon_views.py` (incl. OTP catalog export)
- Templates: `members/templates/members/coupons/` (+ `export_otp.html`)
- Apply: `PaymentHistoryForm.coupon_code`, renew GP amount path in `renew_member`
- Nav: Business Setting → Coupon Management; Reports → Coupon Report
- Export: `/members/coupons/export/` → OTP → `/members/coupons/export/verify/` → CSV + audit
- Tests: `members/tests/test_coupons.py` (4 OK)

## Post-implement verification

| ID | Result | Notes |
|---|---|---|
| C01–C05 | closed | Hub CRUD + status toggle |
| C07–C09 | closed | Add payment applies flat coupon; amount reduced |
| C10–C11 | closed | Report + CSV |
| C06 | closed | OTP catalog export CSV (`/members/coupons/export/`) |

### SSOT fix (2026-12-05) — **closed**

- Shared apply path: `members/utils/coupons.py` (`apply_coupon_to_cleaned` / revert)
- Wired consistently on add payment, renew, upgrade, new-member registration
- Discount permission strip runs after ModelForm `_post_clean` so stamped money is not overwritten
- Session: `54_session_2026-12-05.md` · commit `fb27e0f`

### Remaining / deferred

- PP renew coupon (GP path wired; PP can use Add Payment)

### C06 E2E flow (local) — **PASS** (2026-11-27)

1. Coupon Management → **Export Catalog CSV** → `/members/coupons/export/`
2. OTP emailed to configured OTP/admin emails (and staff email if present)
3. **DEBUG:** flash + page show `DEBUG only — verification code: ######` (and `DEBUG coupon export OTP=…` in server log); also when email fails under DEBUG
4. Invalid OTP → rejected (form stays; “incorrect” message)
5. Valid OTP → `coupon-catalog.csv` with coupon rows (`Content-Disposition: attachment`); `AuditLog` `EXPORT` on `Coupon`
6. Unit: `members.tests.test_coupons.CouponHubTests.test_catalog_export_otp_gate` OK

### Ready for next screen?

- [x] Yes
