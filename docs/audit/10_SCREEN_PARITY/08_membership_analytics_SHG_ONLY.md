# Screen 08 — SHG Membership Analytics ONLY

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Path | `/members/membership-analytics/` |
| Explored | 2026-11-24; **standout redesign + REA verify 2026-11-25** |
| Side | **SHG only** |

## Sidebar

- Members ▾ → **Membership Analytics** (active on this page)
- Related: Reports → Sales Reports; Members → Membership Packages / Memberships

## Page (standout vs GymOWl)

- Hero title + ops-focused subtitle
- **KPI strip:** Sold / Invoice / Paid with **% delta vs prior period** + **Collection rate** (paid ÷ invoice)
- Category cards with icons, sold counts, **share % bars** (4 SHG cats — no Transformation Package)
- Date From/To + Apply/Clear + quick chips: This month / Last 30 days / Today
- Side-by-side current vs previous totals + **Top package** callout
- Table search (client-side) + relative sold bars + Excel/CSV
- Empty state with link to packages

## Data

- Sold = `MemberMembership` with `package` and `start_date` in range
- Invoice = `package.base_rate × sold`
- Paid = sum of non-refund payments on those membership periods
