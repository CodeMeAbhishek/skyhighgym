# App chrome — Sidebar structure (parity note)

| Field | Value |
|---|---|
| GymOWl | App left sidebar (all screens) |
| SHG | App left sidebar (`templates/base.html`) |
| Explored | 2026-11-24 |
| Status | **Implemented** — SHG sidebar regrouped to GymOWl pattern |

**Side inventories:**

- GymOWl: [`00_sidebar_GYMOWL_ONLY.md`](00_sidebar_GYMOWL_ONLY.md)
- SHG: [`00_sidebar_SHG_ONLY.md`](00_sidebar_SHG_ONLY.md)
- REA: `EV-REA-024-GYMOWL-SIDEBAR.json`

## Feature matrix

| ID | Feature | GymOWl | SHG (before) | Decision | Result |
|---|---|---|---|---|---|
| S01 | Order: Dashboard → Enquiry → Follow Up → Members… | Yes | Partial | match | closed |
| S02 | Members expandable with Packages / Memberships | Yes | Flat peers | implement | closed |
| S03 | Reports expandable (Balance / Sales / Expired / Attendance) | Yes | Flat section | implement | closed |
| S04 | Business Setting: Team, Payments, Expenses, Group Classes | Yes | Staff/Classes/Reports mix | implement | closed |
| S05 | Setting: Biometric (+ SHG unmapped punches) | Yes | In Main | implement | closed |
| S06 | Feedback / DietPlan / WhatsApp / Slot / Coupon / Trial / Workout / Membership Analytics | Yes | Missing | defer | deferred |
| S07 | SHG Active/Renewal/Expired/Dues filters | No (page filters) | Sidebar section | nest under Members | closed |

## Post-implement verification (2026-11-24)

| Check | Result |
|---|---|
| REA GymOWl sidebar inventory (`EV-REA-024`) | Done |
| Members expanded on `/members/` with Packages / Memberships / Attendance / status filters | Live OK |
| Business Setting → Team / Payments / Expense / Group Classes | Live expand OK |
| Reports / Setting collapsed when not on those routes | Live OK |
| Deferred GymOWl-only modules | Explicitly deferred |
