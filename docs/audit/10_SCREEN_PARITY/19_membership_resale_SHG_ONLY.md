# 19 — Membership Resale polish (SHG ONLY)

Date: 2026-11-27  
Paths: `/members/<pk>/resale/`, `/members/renewal/`, `/crm/leads/<id>/resale/`, `/dashboard/`  
No GymOWl browsing in this pass.

## Present after polish

| Surface | Detail |
|---------|--------|
| Resale Plan | `/members/<pk>/resale/` — title Resale Plan; payment type `RESALE` |
| Category tabs | Shared `_package_category_picker.html` + `gp_packages_by_category` (Upgrade-compatible) |
| Enquiry → Resale | `/crm/leads/<id>/resale/` — phone match / converted member; else convert with `?intent=resale` |
| Without Resale | Primary switch on `/members/renewal/` (`DueRenewalMemberFilter.without_resale`) |
| Dashboard | Sales card line **Resale** = `sales_resales_n` (`payment_type=RESALE` in date range) |

## E2E disposable IDs (no PII beyond test phones)

| Entity | ID |
|--------|-----|
| Due member | 43 (`RE2E1`, `+919041112244`) |
| Resale payment (due path) | 26 |
| Lead | 10 |
| Enquiry-matched member | 46 (`RE2E2`, `+919041112255`) |
| Enquiry RESALE payment | 34 |
