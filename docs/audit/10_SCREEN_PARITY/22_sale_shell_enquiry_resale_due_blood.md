# Screen 22 — Sale shell / Enquiry Resale / Without Resale / Blood group

| Field | Value |
|-------|-------|
| Date | 2026-11-26 |
| Status | **Shipped** — UI E2E verified |

Closes deferred gaps from screens 15 / 19 / 11 / 21.

## Matrix

| ID | Feature | Result |
|----|---------|--------|
| S01 | Firm/GST/vax/Aadhaar/contact on Renew · Resale · Upgrade | **closed** — `_sale_member_profile.html` |
| S02 | Enquiry → Resale (`/crm/leads/<id>/resale/`) | **closed** — phone match or converted member |
| S03 | Due list Without Resale Payment | **closed** — `DueRenewalMemberFilter.without_resale` |
| S04 | Member blood_group + ID card | **closed** — migration `0038` |

## UI E2E (2026-11-26)

1. `/members/32/resale/` — Member / billing details prefilled (O+, GSTIN, Parity Firm)
2. `/members/32/renew/` — same profile block
3. `/members/32/membership/30/upgrade/` — same profile block + Back to Parity Tester
4. `/members/renewal/?without_resale=on` — Parity Tester (has RESALE payments) excluded; present without filter
5. `/crm/leads/3/resale/` → redirected to Resale Plan for Parity Tester; Resale CTA on lead detail + enquiry list
6. `/members/32/edit/` — Blood Group O+; ID card front Blood Group = **O+** (95×60 mm)
7. Invoice print media — `body.shg-print-doc`, `@page { margin: 0 }`, `.app-topbar` / `.app-sidebar` display none; member detail `← Members` top link
