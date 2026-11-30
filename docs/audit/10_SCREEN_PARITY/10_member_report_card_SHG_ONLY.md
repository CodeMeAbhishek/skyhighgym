# Screen 10 — SHG Members Report Card ONLY

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Paths | `/members/reports/report-cards/` (+ add/edit/detail/delete); `/members/<pk>/report-cards/` |
| Explored | 2026-11-24 (post-build UI) |
| Side | **SHG only** |

## Sidebar

- Reports ▾ → **Members Report Card**
- Member detail → **Report Card** button

## List

- Date from/to, search (name/reg/phone)
- Columns: Member, Date, Number (count for member), Weight, BMI
- Add report card CTA; empty state

## Form / detail

- Basic + composition + circumferences (In/Cm → stored cm)
- BMI auto from height/weight
- Detail KPIs + vs previous deltas
- Optional sync of age/height/weight into existing `MemberBodyProfile`
