# Screen 14 — Group Classes (GymOWl ONLY)

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `https://admin.gymowl.in/group-classes/list` |
| Related | `https://admin.gymowl.in/group-classes/slot-member-list` (Booking Members); `view-class/{id}` |
| Explored | 2026-11-25 (Cursor browser; empty gym — Create New modal opened, **no** Add/save) |
| Side | **GymOWl only** |

## Nav placement

- **Business Setting → Group Classes** (peer of Payments, Expenses, Coupon, Trial)
- In-page link/button: **Booking Members** → `/group-classes/slot-member-list`

## Group Class Booking — list (`/group-classes/list`)

### Layout

- Title: **Group Class Booking**
- Primary CTAs: **Booking Members**, **Create New**
- Date filter: single `dd-mm-yyyy` + **Apply** / **Clear**
- Empty state (this gym): **No Classes Found** / “Please create new.”

### Create New modal (Add New Class) — observed fields

| Field | Required | Control | Notes |
|---|---|---|---|
| Class Name | Yes | text | `name=class_name` |
| Interval | Yes | custom dropdown `#interval` | Duration preset (not weekday recurrence) |
| Start Time | Yes | time picker `hh:mm` | |
| End Time | Yes | time picker `hh:mm` | |
| Start Date | Yes | date `dd-mm-yyyy` | Range start |
| End Date | Yes | date `dd-mm-yyyy` | Range end |
| Capacity (No of members) | Yes | number | `name=capacity` |
| Submit | | **Add Group Class** | Not clicked (no mutation) |

### Interval enum (opened dropdown — no save)

- `30 min`
- `1 hour`
- `1 hour 30 min`
- `2 hours`

Interpretation: Interval is **session length**, used with Start/End **date range** to schedule class instance(s). No instructor field on create modal.

### APIs (catalogued — not exercised)

| Route name | URI | Role |
|---|---|---|
| `admin.group.classes.list` | `group-classes/list` | Hub |
| `admin.group.classes.create` | `group-classes/create-class` | POST create |
| `admin.group.classes.delete` | `group-classes/delete-class` | POST delete |
| `admin.group.classes.view` | `group-classes/view-class/{id}` | Detail / roster |
| `admin.group.update.interest` | `group-classes/update-interest` | Waitlist / interest |
| `admin.group.classes.status` | `group-classes/class-status` | Cancel / activate class |
| `admin.member.status.update` | `group-classes/member-status` | Member booking status |
| `admin.group.member.list` | `group-classes/slot-member-list` | Booking Members hub |

### Feature IDs (catalog)

- GRP-001 Schedule · GRP-002 Create · GRP-003 Booking members · GRP-004 Capacity · GRP-005 Class status · GRP-006 Waitlist

## Booking Members (`/group-classes/slot-member-list`)

- Title: **Member Booking**
- Back arrow to classes list
- Filters: **Search**, date `dd-mm-yyyy`, **Apply** / **Clear**
- Empty: **No Members Found**
- No create CTA on this page (bookings happen from class detail / elsewhere)

## Detail / roster (not live on this gym)

- Empty list → `view-class/{id}` not opened.
- Expected from APIs + catalog: roster, capacity, interest/waitlist (`update-interest`), member status (`member-status`), class status toggle (`class-status`), delete (`delete-class`).

## Safety

- No GymOWl create/delete/status/interest POSTs.
- No PII captured (empty lists).
