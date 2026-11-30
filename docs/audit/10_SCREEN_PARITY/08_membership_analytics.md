# Screen 08 — Membership Analytics (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/membership-anlytics/list` |
| SHG path | `/members/membership-analytics/` |
| Explored date | 2026-11-24; REA + standout pass 2026-11-25 |
| Status | **Done** — SHG-native standout (not visual clone) |

**Side inventories:**

- GymOWl: [`08_membership_analytics_GYMOWL_ONLY.md`](08_membership_analytics_GYMOWL_ONLY.md)
- SHG: [`08_membership_analytics_SHG_ONLY.md`](08_membership_analytics_SHG_ONLY.md)

## Approach

Cover GymOWl **capabilities** (category filter, date range, package-tier table, period compare, export, nav) then **stand out**: KPI deltas, collection rate, category share bars, top-package callout, quick date chips, table search — inside SHG Bootstrap shell (`--primary-dark` / `--accent-*`).

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| MA01 | Nav under Members | Yes | Yes | implement | **closed** |
| MA02 | Category cards / filter | Yes (5 types) | Yes (4 SHG cats + share) | implement | **closed** |
| MA03 | Date Apply/Clear | Yes | Yes + quick chips | implement | **closed** |
| MA04 | Package table columns | Yes | Yes | implement | **closed** |
| MA05 | Current vs Previous period | Labels / N/A | Totals + % deltas | implement | **closed** |
| MA06 | XLS/CSV export | Yes | Yes | implement | **closed** |
| MA07 | Rows per page / pagination | Yes (5 default) | Yes (10–100) | implement | **closed** |
| MA08 | Horizontal bar compare by sold | No | Yes | SHG-plus | **closed** |
| MA09 | Transformation Package category | Yes | No | deferred | no SHG package category |
| MA10 | Collection rate + top package + search | No | Yes | SHG-plus standout | **closed** |

## Implementation

- `members/utils/membership_analytics.py` — aggregation + deltas / share / top package
- `members/membership_analytics_views.py` — page + export
- `members/templates/members/membership_analytics.html` — standout UI
- Nav: Members ▾ → Membership Analytics
- Tests: `members/tests/test_membership_analytics.py` (4 OK)

## Post-implement verification

REA CDP inspect GymOWl `/membership-anlytics/list` + SHG `/members/membership-analytics/` on 2026-11-25 (no GymOWl XLS).

| ID | Status | Notes |
|---|---|---|
| MA01–MA07 | closed | Capability parity holds |
| MA08 / MA10 | closed | Standout KPIs + bars + search live with real sold data |
| MA09 | deferred | Transformation Package not in SHG catalog |

### Ready for next screen?

- [x] Yes
