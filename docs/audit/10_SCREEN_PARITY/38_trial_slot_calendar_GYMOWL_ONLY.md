# Screen 38 — GymOWl Trial Slot Calendar ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Paths | `/trial/list`, `/trial/slot-member-list`, create modal on list |
| Explored | 2026-11-27 (browser, READ ONLY — no Create/Save) |
| Side | **GymOWl only** |

## Product intent (observed)

Trial slots are **capacity windows for free trials**, listed under Business Setting → **Trial Management**. Empty gym had no bookings; create flow is slot scheduling (activity + time range), separate from enquiry “Book a Trial” flags. Booking roster lives at `/trial/slot-member-list` titled **Member Bookings** (GymOWl naming — bookings are trial attendees, not necessarily admitted members).

## Nav

- Business Setting → **Trial Management** → `/trial/list`
- Related: Slot Management (facility slots — out of scope), Group Classes (parallel create shape)

## `/trial/list` — Trial Slot List

| Element | Observation |
|---|---|
| Page title | Trial Slot List - GymOWl |
| H1 | **Trial Bookings** |
| Primary CTA | **Create New** (opens modal; not submitted) |
| Filter | Date (`dd-mm-yyyy`) + **Apply** / **Clear** |
| Empty | “**No Trials Found**” / “Please create new.” |

## Create New modal — “Add New Slot” (not submitted)

Section: **Trial Slot Info**

| Field | Required | Control |
|---|---|---|
| Activity Type | Yes | Custom dropdown (“Select Activity”) |
| Interval | Yes | Custom dropdown (“Select”) — duration preset (same family as Group Classes) |
| Start Time | Yes | `hh:mm` |
| End Time | Yes | `hh:mm` |
| Start Date | Yes | `dd-mm-yyyy` |
| End Date | Yes | `dd-mm-yyyy` |
| Submit | | **Add Trial Slot** — **not clicked** |

No capacity/trainer fields visible on this modal (capacity may be implicit or on view-slot). Interval mirrors group-class session length, used with date range to expand slots.

## `/trial/slot-member-list` — booking roster

| Element | Observation |
|---|---|
| Title | Members List / H1 **Member Bookings** |
| Back | arrow_back |
| Search | text |
| Date filter | `dd-mm-yyyy` + Apply / Clear |
| Empty | “**No Members Found**” |

## APIs (Ziggy catalog — not exercised)

| Route | URI | Method |
|---|---|---|
| `admin.trial.slot.list` | `trial/list` | GET |
| `admin.trial.slots.create` | `trial/create-slot` | POST |
| `admin.trial.slots.delete` | `trial/delete-slot` | POST |
| `admin.trial.slot.view` | `trial/view-slot/{id}` | GET |
| `admin.slot.update.interest` | `trial/update-interest` | POST |
| `admin.trial.slots.status` | `trial/trial-status` | POST |
| `admin.trial.member.list` | `trial/slot-member-list` | GET |

## Labels / statuses seen

- List empty copy only (no live slot rows on this gym)
- Modal labels as above; roster empty copy “No Members Found”
- Status APIs exist (`trial-status`, `update-interest`) — UI values not observed without bookings

## Out of scope here

Facility `/slots/*`, Group Classes calendar, public self-serve booking, SMS.
