# Screen 10 — Members Report Card (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/report/member-report-card` |
| SHG path | `/members/reports/report-cards/` |
| Explored date | 2026-11-24 |
| Status | **Done** — full SHG module |

**Side inventories:**

- GymOWl: [`10_member_report_card_GYMOWL_ONLY.md`](10_member_report_card_GYMOWL_ONLY.md)
- SHG: [`10_member_report_card_SHG_ONLY.md`](10_member_report_card_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| RC01 | Reports nav entry | Yes | Yes | implement | **closed** |
| RC02 | List Members/Date/Number + Search | Yes | Yes (+ weight/BMI) | implement | **closed** |
| RC03 | Add Report Card (full fields) | Yes | Yes | implement | **closed** |
| RC04 | Edit / Detail / Delete | Yes | Yes | implement | **closed** |
| RC05 | Member-scoped history | Yes | Yes | implement | **closed** |
| RC06 | In/Cm units | Yes | Yes (store cm) | implement | **closed** |
| RC07 | Prior snapshot deltas | Implied | Yes | SHG-plus | **closed** |

## Implementation

- Model `MemberReportCard` + migration `0031`
- Views: [`members/report_card_views.py`](../../members/report_card_views.py)
- Form with unit conversion: `MemberReportCardForm`
- Permissions seeded via `ensure_member_report_card_role_permissions`
- Tests: `members/tests/test_member_report_card.py` (6 OK)

## Post-implement verification

Re-opened GymOWl `/report/member-report-card` (0 cards) and SHG `/members/reports/report-cards/` on 2026-11-24.

| ID | Status | Notes |
|---|---|---|
| RC01 | closed | Reports ▾ → Members Report Card active |
| RC02 | closed | Date range + search + empty state; columns Member/Date/Number/Weight/BMI |
| RC03–RC06 | closed | Add/edit/detail/delete + In→cm tested |
| RC07 | closed | Detail shows Δ vs previous when present |
