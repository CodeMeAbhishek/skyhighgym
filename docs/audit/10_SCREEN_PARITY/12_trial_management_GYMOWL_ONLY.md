# Screen 12 — GymOWl Trial Management ONLY

| Field | Value |
|---|---|
| App | GymOWl |
| Path | `/trial/list` |
| Explored | 2026-11-24 (CDP) |
| Side | **GymOWl only** |

## Nav

- Business Setting → **Trial Management**

## List

- Title: **Trial Bookings**
- CTA: **Create New**
- Date filter + Apply / Clear
- Empty: “No Trials Found / Please create new.”

## Create New (modal; not submitted)

- Activity Type *
- Interval *
- Start Time * / End Time * (hh:mm)
- Start Date * / End Date * (dd-mm-yyyy)

## APIs (Ziggy)

- `trial/list`, `trial/create-slot`, `trial/delete-slot`, `trial/view-slot/{id}`
- `trial/slot-member-list`, `trial/update-interest`, `trial/trial-status`

## Intent

Slot calendar for free trials (capacity windows), separate from enquiry “Book a Trial” flags.
