# Screen 19 — Membership Resale

| Field | Value |
|-------|-------|
| GymOWl path | `/members/profile/sale/resale?id={memberId}` → POST `submit-resale` |
| SHG path | `/members/<pk>/resale/` |
| Explored date | 2026-11-27 (polish R03/R06/R07/R08) |
| Status | **Implemented** — core + enquiry path + Without Resale + dash Resale KPI + category tabs |

Separate inventories: `19_membership_resale_GYMOWL_ONLY.md`, `19_membership_resale_SHG_ONLY.md`.

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap | Decision |
|----|---------|--------|-----|-----|----------|
| R01 | Entry from membership lifecycle (Resale) | Yes | Yes | — | **closed** |
| R02 | Resale Plan sale form | Yes | Yes | — | **closed** |
| R03 | Package picker + category tabs | Yes (tabs) | Tabs via shared `_package_category_picker.html` | partial → closed | **closed** (reuses Upgrade picker) |
| R04 | Distinct sale / reporting tag | `submit-resale` | `RESALE` | — | **closed** |
| R05 | Client contact / GST / vax / Aadhaar block | Yes | `_sale_member_profile.html` | — | **closed** (screen 22) |
| R06 | Enquiry → resale | `enquiry/resale` | `/crm/leads/<id>/resale/` | deferred → closed | **closed** |
| R07 | Due list “Without Resale” filter | Yes (screen 11) | `/members/renewal/?without_resale=on` primary switch | deferred → closed | **closed** |
| R08 | Dashboard Resale count | N/A / ops need | Sales card **Resale** = `payment_type=RESALE` in range | deferred → closed | **closed** |

## Post-implement verification (2026-11-27)

| ID | Feature | Result | Notes |
|----|---------|--------|-------|
| R03 | Category tabs | **closed** | Resale form: General Training / Transformation tabs; Transform tab shows only pkg 7 |
| R06 | Enquiry → resale | **closed** | `/crm/leads/10/resale/` → `/members/46/resale/`; lead linked to member 46 |
| R07 | Without Resale | **closed** | Member 43 present without filter; excluded with `?without_resale=on` after RESALE #26 |
| R08 | Dashboard Resale | **closed** | `/dashboard/` Sales card shows Resale ≥ 1 for test day |

### UI E2E (disposable phones +91904…)

| Step | Result | IDs / URLs |
|------|--------|------------|
| Due member + Without Resale | **PASS** | Member **43** `RE2E1` `+919041112244` — `/members/renewal/?without_resale=on&search=RE2E1` |
| Resale submit | **PASS** | Payment **#26** `RESALE` ₹150 — `/members/43/payment/26/invoice/` |
| After resale, Without Resale empty | **PASS** | Same search + filter → no rows |
| Category tabs switch | **PASS** | Transform tab → package 7 only |
| Enquiry → resale path | **PASS** | Lead **10** → member **46** Resale Plan |
| Enquiry member RESALE | **PASS** | Payment **#34** `RESALE` on member 46 (path UI + payment recorded) |
| Dashboard Resale > 0 | **PASS** | Sales card Resale count for 2026-11-27 |

GymOWl re-check (read-only): Resale Plan category tabs still switch package radios; Due Membership Report nav still lists Without Resale Payment. No submit.

### Shared picker conflict note

Upgrade agent owns `_package_category_picker.html` (radio + Bootstrap tabs). Resale/Renew **reuse** it via `members/package_picker.py` → `packages_by_category`. Do not invent a second select-filter picker.

### Ready for next screen?

- [x] Yes — Resale polish R03/R06/R07/R08 closed
