# Screen 14 — Group Classes (parity note)

| Field | Value |
|---|---|
| GymOWl path | `/group-classes/list` (+ `/group-classes/slot-member-list`) |
| SHG path | `/classes/` (+ `/classes/bookings/`) |
| Explored date | 2026-11-25 |
| Status | Closed (agreed implement set) |

**Side inventories:**

- GymOWl: [`14_group_classes_GYMOWL_ONLY.md`](14_group_classes_GYMOWL_ONLY.md)
- SHG: [`14_group_classes_SHG_ONLY.md`](14_group_classes_SHG_ONLY.md)

## Feature matrix

| ID | Feature | GymOWl | SHG | Decision | Result |
|---|---|---|---|---|---|
| GC01 | Nav Group Classes | Yes | Yes | closed | **closed** |
| GC02 | List + date filter | Date Apply/Clear | Upcoming/past/all + search + date Apply/Clear | implement date filter | **closed** |
| GC03 | Create name / times / capacity | Yes | Yes | closed | **closed** |
| GC04 | Interval + Start/End Date expand | Duration enum + date range | Interval presets + start/end → one row/day | implement | **closed** |
| GC05 | Instructor on form | No on create | Yes | SHG-plus | **closed** |
| GC06 | Booking Members hub | Search + date | Search + date + cancel from list | implement search/date/cancel | **closed** |
| GC07 | Capacity | Yes | Seats = booked+attended; unique non-cancelled | unique active booking | **closed** |
| GC08 | Class activate / deactivate | class-status API | List/detail Deactivate/Activate (`is_active`) | list toggle | **closed** |
| GC09 | Waitlist when full | update-interest | `waitlist` status + Promote | waitlist + promote | **closed** |
| GC10 | Member attended / no-show | member-status | Roster Attended / No-show actions | implement | **closed** |
| GC11 | Block book on past (server) | n/a | Form + view reject book/cancel on past | implement | **closed** |
| GC12 | Master calendar UI | Catalog “calendar” | Table list | defer | **deferred** |
| GC13 | Slot Management | Separate module | Skip | defer | **deferred** |
| GC14 | Member self-book / SMS | — | — | defer | **deferred** |

## Build order

1. Phase 1 — Harden + list/booking polish — done  
2. Phase 2 — Interval duration + date-range expand — done  
3. Phase 3 — Waitlist + attended/no-show — done  
4. Re-verify both UIs — done  

## Files touched

- `classes/models.py`, `forms.py`, `views.py`, `urls.py`
- `classes/templates/classes/*`
- `classes/migrations/0002_waitlist_status_and_unique_booking.py`
- `members/tests/test_phase6_crm_classes.py`
- This note + `05_plus_remaining.md`

## Post-implement verification

| ID | Result | Notes |
|---|---|---|
| GC02 | closed | SHG list Date + Apply/Clear; GymOWl still date Apply/Clear |
| GC04 | closed | Create: Interval 30/60/90/120 + start/end date expands daily rows |
| GC06 | closed | Bookings hub search + date + Cancel |
| GC07 | closed | UniqueConstraint non-cancelled; capacity uses booked+attended |
| GC08 | closed | Deactivate/Activate on list + detail |
| GC09 | closed | Full → waitlist; Promote when seat free |
| GC10 | closed | Attended / No-show on roster |
| GC11 | closed | Past sessions reject book + cancel server-side |
| GC12–14 | deferred | Calendar / slots / self-serve — unchanged |

### Remaining / deferred

- GC12 calendar · GC13 slots · GC14 self-serve/SMS · hard delete (prefer deactivate)

### Ready for next screen?

- [x] Yes
