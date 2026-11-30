# Screen 14 — Group Classes (SHG ONLY)

| Field | Value |
|---|---|
| App | Sky High Gym (SHG) |
| Path | `/classes/` |
| Related | `/classes/bookings/`; `/classes/add/`; `/classes/<pk>/`; `/classes/<pk>/edit/`; `/classes/<pk>/toggle-status/`; booking cancel/status |
| Explored | 2026-11-25 (live UI + `classes/` app code); **re-verified post-implement 2026-11-25** |
| Side | **SHG only** |

## Nav

- Business Setting → **Group Classes** (`classes:class_list`)
- Business Setting → **Class bookings** (`classes:booking_list`) — SHG extra vs GymOWl single hub link

## Group Classes list (`/classes/`)

- Title: Group Classes
- CTAs: **Bookings**, **Schedule class** (manage)
- Filters: show = Upcoming | Past | All; **Date** + **Apply** / **Clear**; search class/trainer
- Table: Class (Inactive badge), Date, Time, Instructor, Capacity `booked/cap`, **Open**, **Deactivate/Activate**
- Pagination when needed
- Empty: “No classes for this filter.”

## Schedule create form (`/classes/add/`)

- Fields: name, description, instructor (trainers), **Interval** (30/60/90/120 or manual), start_time, end_time, **start_date**, **end_date**, capacity, is_active
- Save expands one `GroupClass` per day from start through end (inclusive, max 90 days)
- Interval preset fills end time from start (JS + server)

## Edit form (`/classes/<pk>/edit/`)

- Single-session edit: name, description, instructor, session_date, start/end, capacity, is_active

## Class detail

- Header: name, date, time, instructor; Back; Edit; Deactivate/Activate
- Capacity line + Full badge + waitlist count badge
- Roster: Member, Status (booked/waitlist/attended/no-show), Booked time; actions: Promote, Attended, No-show, Cancel
- Book form (manage): when not past and active; if full, labels “Add to waitlist”
- Past: “Past class — booking closed.”; POST book/cancel rejected server-side

## Class bookings hub (`/classes/bookings/`)

- Title: Class Bookings; link back to schedule
- Filters: Search + Date + Apply/Clear
- Default: non-cancelled with `session_date >= today` (or exact date when Date set)
- Columns: Class, When, Member, Status, Instructor, Open, **Cancel**

## Model / permissions (code)

- `GroupClass`: name, description, instructor FK, session_date, start/end time, capacity, is_active
- `ClassBooking`: booked | waitlist | attended | no_show | cancelled
- UniqueConstraint: one non-cancelled booking per (group_class, member)
- Seats = booked + attended; waitlist when full
- Auth: Member/Employee view/change proxies — no dedicated GroupClass RBAC

## URLs

| Path | Name |
|---|---|
| `/classes/` | `class_list` |
| `/classes/add/` | `class_add` |
| `/classes/<pk>/` | `class_detail` |
| `/classes/<pk>/edit/` | `class_edit` |
| `/classes/<pk>/toggle-status/` | `class_toggle_status` |
| `/classes/bookings/` | `booking_list` |
| `/classes/bookings/<pk>/cancel/` | `booking_cancel` |
| `/classes/bookings/<pk>/status/` | `booking_set_status` |

## Still not on SHG (deferred / out of scope)

- Master calendar UI
- Slot Management / trial slots
- Member self-booking / SMS
- Hard delete of classes (prefer deactivate)
