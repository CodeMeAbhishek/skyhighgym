# Screen 09 — GymOWl DietPlan Management ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Paths | `/diet/public-list`, `/diet/private-list` |
| Explored | 2026-11-24 (live UI + CDP text; no Create/assign/PDF) |
| Side | **GymOWl only** |
| Nav | Top-level **DietPlan Management** |

## Page chrome

- Title: **Diet Plan Management**
- CTA: **Create Diet Plan** (not invoked)
- Tabs: **Public** / **Private**
- Heading: **All Diet Plan(s) (N)**

## Public list (observed)

- Count: **7** named templates, e.g. INSTANT WEIGHT LOSS DIET, WEIGHT LOSS DIET SCHEDULE, BODY BUILDING DIET, WEIGHT GAIN, HEART HEALTHY & HIGH CHOLESTROL & HIGH BLOOD PRESSURE
- Per card: Search Members, expand/collapse, `more_vert`
- Meal row labels: Food Type · Timing · Diet · Description
- Pagination: Previous / numbered / Next · Rows per page (5)

## Private list

- Count: **0** (empty) on this gym

## Companion routes (catalog; not all opened)

- `diet/submit` (POST create/edit)
- `diet/assign` (POST)
- `diet/detail`, `diet/export-diet-pdf`, `diet/delete-diet`
- `diet/member-list`

## Not invoked

- Create/Edit/Delete, assign, PDF download
