# Screen 41 — Check-in / Attendance (parity note)

| Field | Value |
|-------|-------|
| GymOWl | Live Members + Present + Attendance Report + Biometric |
| SHG | Attendance Overview + Live check-ins + Unlinked + Report |
| Explored | 2026-11-28 |
| Status | Compared (REA + live UI); no implement in this pass |

Side notes: `41_checkin_attendance_GYMOWL_ONLY.md`, `41_checkin_attendance_SHG_ONLY.md`.

## Feature matrix

| ID | Feature | GymOWl | SHG | Gap |
|----|---------|--------|-----|-----|
| C01 | Live who-is-in list | `/report/live-members` | `/members/attendance/live/` | Near — SHG is punch feed; GymOWl adds membership/trainer cols |
| C02 | Present / absent views | Present + Absent KPIs | Overview + report | Partial naming |
| C03 | Attendance report + XLS | Yes | Yes | Near |
| C04 | Front-desk manual “Check In” button | Not found on live surfaces | Explicitly **no manual marking** on live feed | Same intent: biometric-first |
| C05 | Unmapped device PIN queue | Not a first-class nav item observed | **Unlinked check-ins** (+ large backlog) | SHG stronger for ops |
| C06 | Leaders / streaks | — | Leaders page | SHG plus |

## Why staff may “not see” check-in working

Live punches arrive, but many show **Unmapped** until Door PIN is linked to a member. That is expected with biometric-first design — not a missing Check In button like a kiosk mark-present control.

## Post-implement verification

- N/A this pass (compare only).
