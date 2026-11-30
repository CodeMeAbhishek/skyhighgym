# Screen 11 — GymOWl Due Membership Report ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `/report/due-membership-report?start_date=…&end_date=…` |
| Explored | 2026-11-27 (browser snapshot + CDP; read-only) |
| Side | **GymOWl only** |

## Nav

- Reports ▾ → **Due Membership Report**
- Default query window: today → a few days ahead (observed `2026-11-27`–`2026-11-30`)

## KPIs (above filters)

- **Members** — count in window (observed `6`)
- **Expected Business** — sum of membership prices in window (observed `67000`)

## Filters / actions

- Date from / to (calendar window on membership **end** date; `dd-mm-yyyy`)
- Checkbox **Without Resale Payment** (`without_resal`, unchecked by default)
- Checkbox **Exclude Upcoming Members** (`exclude_members`, unchecked by default)
- Dropdown **Select Membership Type**
- Dropdown **Select Trainer**
- Dropdown **Select Closed By**
- Search (name / number)
- **Apply** / **Clear**
- **Generate XLS Report** (download)

## Table columns (observed)

| Column | Notes |
|---|---|
| Client Id | Often blank |
| Name & Number | Link + phone |
| Membership Type | e.g. General Training |
| Start Date | `dd-mm-yyyy` |
| End Date | `dd-mm-yyyy` (filter target) |
| Assign Trainer | e.g. skyhigh gym |
| Membership Price | ₹ amount |
| Discount Given | ₹ amount |
| Closed By | Staff who closed sale |

## Pagination

- Page size control (observed `5` rows/page)
- Previous / numbered pages / Next

## Intent (from UI)

Memberships whose **end date falls in the selected date range** — renewal pipeline list + XLS export, not payment balance dues.
