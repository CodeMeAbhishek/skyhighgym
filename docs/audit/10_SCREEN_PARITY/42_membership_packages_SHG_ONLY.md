# Screen 42 — Membership Packages (SHG ONLY)

| Field | Value |
|---|---|
| Path | `/members/packages/` |
| Explored | 2026-11-29 |

## Layout (after parity pass)

- Title: **Membership packages** + **Add package**
- Category count cards (General Training / Personal Training / Complete Fitness / Group Exercise / Transformation) — clickable filters
- Search by package name
- Active only / Show all toggle
- Table columns: Name, Category, Program, Duration, **Sessions**, Price, GST %, Status, Edit / Activate|Deactivate
- Pagination

## Catalogue rows (re-synced 2026-12-02 from live GymOWl)

Production had old seed plans still **active** (`1 Day Pass`, `Monthly/Quarterly/Annual General`, seed PT). Ran `sync_gymowl_package_catalogue` against live DB — extras deactivated; active set matches GymOWl.

| Name | Category | Duration | Sessions | Price | Status |
|---|---|---|---|---|---|
| GYM WORKOUT | General Training | 1 months | 25 | ₹3000.00 | Active |
| GYM WORKOUT | General Training | 3 months | 75 | ₹7000.00 | Active |
| GYM WORKOUT | General Training | 6 months | 150 | ₹11000.00 | Active |
| GYM WORKOUT | General Training | 12 months | 300 | ₹18000.00 | Active |
| Gym Workout | General Training | 2 months | 50 | ₹6000.00 | Inactive |
| GYM WORKOUT | General Training | 8 months | 200 | ₹13000.00 | Inactive |
| GYM WORKOUT | General Training | 13 months | 325 | ₹13000.00 | Inactive |
| Personal Training | Personal Training | 1 months | 12 | ₹9000.00 | Active |
| Personal Training | Personal Training | 2 months | 24 | ₹18000.00 | Active |
| Personal Training | Personal Training | 3 months | 36 | ₹25000.00 | Active |

## Non-catalogue leftovers (kept for history, inactive)

| Name | Duration | Price | Status after sync | List UI |
|---|---|---|---|---|
| GYM WORKOUT(4 days) | 4 days | ₹1.00 | Inactive | Hidden from catalogue list/counts |
| Imported Plan | 1 months | ₹8000.00 | Inactive | Hidden from catalogue list/counts |

## Code

- Model: `MembershipPackage` (`session_limit`, `base_rate`, `rack_rate`, `category`, …)
- Views: `members/package_views.py`
- Sync: `python manage.py sync_gymowl_package_catalogue`
