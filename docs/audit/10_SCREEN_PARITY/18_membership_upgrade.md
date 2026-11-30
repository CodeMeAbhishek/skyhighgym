# Screen 18 — Membership Upgrade

| Field | Value |
|---|---|
| GymOWl path | `/members/profile/upgrade-membership?member_id=&membership_id=` |
| SHG path | `/members/<pk>/membership/<membership_pk>/upgrade/` |
| Explored date | 2026-11-27 |
| Status | **Implemented** — core upgrade + polish (U04 tabs, U06 discount/surcharge, U09 grace) |

Separate inventories: `18_membership_upgrade_GYMOWL_ONLY.md`, `18_membership_upgrade_SHG_ONLY.md`.

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Decision |
|---|---|---|---|---|---|
| U01 | Entry from active membership menu | Yes (Upgrade) | Yes | — | **closed** |
| U02 | Upgrade Plan form (existing + picker + pay) | Yes | Yes | — | **closed** |
| U03 | Existing plan details (pkg/dates/paid credit) | Yes | Yes | — | **closed** |
| U04 | Package picker by category | Yes (tabs) | Yes (tabs via `_package_category_picker.html`) | — | **closed** |
| U05 | Upgrade due = selected − credit | Yes | Yes (+ discount/surcharge) | — | **closed** |
| U06 | Discount / surcharge / taxes / rem due | Yes | Discount + surcharge + pay/rem; firm/GSTIN via screen 22 | partial taxes UI | **closed** (core); firm block closed |
| U07 | Submit creates sale + invoice path | Yes | PaymentHistory `UPGRADE` + invoice | — | **closed** |
| U08 | Dashboard Upgrade count | Live | Counts `UPGRADE` in range | — | **closed** |
| U09 | Upgrade grace days on package | Package **Upgrade Days** | `MembershipPackage.upgrade_grace_days` + form override extends end date | — | **closed** |
| U10 | Firm/GSTIN billing on upgrade form | Yes | Yes (`_sale_member_profile`) | — | **closed** |

## Files touched (polish)

- `members/models.py` — `upgrade_grace_days`, `PaymentHistory.surcharge_amount`
- `members/migrations/0050_package_upgrade_grace_days.py`
- `members/membership_upgrade.py` — due math + grace on end date
- `members/forms.py` — UpgradeMembershipForm discount/surcharge/grace; package form field
- `members/package_picker.py` — shared category grouping
- `members/templates/members/_package_category_picker.html` — reusable tabs (Resale can reuse)
- `members/templates/members/membership_upgrade_form.html`
- `members/views.py` — upgrade POST + invoice surcharge display context

## Post-implement verification

| ID | Feature | Result | Notes |
|---|---|---|---|
| U01 | Entry Upgrade CTA | **closed** | Member detail row |
| U02 | Upgrade Plan form | **closed** | Existing details + picker + pay |
| U03 | Existing plan + credit | **closed** | Prorated remaining paid |
| U04 | Category tabs | **closed** | GT / PT / Transformation tabs; browser + client GET |
| U05 | Due = selected − credit | **closed** | Live preview |
| U06 | Discount + surcharge | **closed** | Due = pkg − credit − discount + surcharge; persisted on UPGRADE payment |
| U07 | Submit + UPGRADE payment | **closed** | See E2E IDs below |
| U08 | Dashboard Upgrade count | **closed** | Dashboard showed **Upgrade 5** for today after E2E |
| U09 | Grace / extra days | **closed** | End date moved +7 days (payment #31) |
| U10 | Firm/GSTIN block | **closed** | `_sale_member_profile` |

GymOWl re-check (read-only, 2026-11-27): Upgrade Plan form still has category tabs, Total Discount, Surcharges, Selected−Paid due. Package edit modal shows **Upgrade Days** (not saved). No Submit performed.

### E2E matrix (disposable members, series A, phones +91902…)

| Flow | Result | Member | Membership | Payment | URL notes |
|---|---|---|---|---|---|
| Active GP Monthly seed | PASS | 47 / A8 / +91902111001 | 46 | (seed GYM) | — |
| Upgrade + **discount** ₹300 → Quarterly | **PASS** | 47 | 46 → Quarterly General | **#29** UPGRADE disc=300 amt=2441.94 | `/members/47/payment/29/invoice/` |
| Upgrade + **surcharge** ₹250 → Quarterly | **PASS** | 48 / A9 / +91902111002 | 47 | **#30** UPGRADE sur=250 amt=2991.94 | `/members/48/payment/30/invoice/` |
| Upgrade + **grace 7 days** (end moves) | **PASS** | 49 / A10 / +91902111003 | 48 end **2027-03-01** | **#31** | Expected = package end + 7 |
| Category tabs GT→**PP** pick | **PASS** | 50 / A11 / +91902111004 | 49 → Monthly Personal Training (PP) | **#32** | — |
| UI tabs + discount/surcharge/grace fields | **PASS** | 54 / A13 / +91902111005 | 55 | — | `/members/54/membership/55/upgrade/` |
| Dashboard counts UPGRADE | **PASS** | — | — | 5 today | `/dashboard/` shows Upgrade **5** |

### Remaining / deferred

- Full GymOWl tax-picker UX on upgrade (CGST/SGST lines already optional via Apply taxes)

### Ready for next screen?

- [x] Yes — Resale can reuse `_package_category_picker.html` + `package_picker.packages_by_category`
