# Screen 08 — GymOWl Membership Analytics ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/membership-anlytics/list` (typo in product URI) |
| Explored | 2026-11-24; **REA re-capture 2026-11-25** |
| Side | **GymOWl only** |
| Nav | Members ▾ → Membership Analytics |
| REA | CDP `9222` → `inspect_web_page` on Membership Analytics; SPA asset `MembershipAnalytics-*.js` |

## Page chrome

- Title: **Membership Analytics**
- Package-type strip (clickable cards / tabs — icons only, no live sold counts in empty gym):
  - General Training
  - Personal Training
  - Group Ex
  - Complete Fitness
  - Transformation Package
- Date range: two `dd-mm-yyyy` fields → **Apply** / **Clear**
- CTA: **Generate XLS Report** (not downloaded during inventory)
- API companion: `membership-anlytics/csv` (GET); filtered URL used `plan_type_id=&start_date=&end_date=`

## Summary strip

- **Current Report:** date range or `N/A` (still N/A after Apply on this tenant)
- **Previous Report:** prior period compare or `N/A`

## Table columns

| Column |
|---|
| Package Name |
| Duration |
| Invoice Amount |
| Sessions |
| Paid Amount |
| Memberships Sold |

## Pagination

- Previous / numbered / Next
- Rows per page (observed **5**)

## Flows observed (read-only)

1. Land list → empty table + five category cards + filters
2. Apply `01-01-2024`–`25-11-2026` (no GymOWl save/export) → still empty rows / N/A reports on this gym
3. XLS **not** downloaded

## Not invoked

- Generate XLS download, destructive actions
