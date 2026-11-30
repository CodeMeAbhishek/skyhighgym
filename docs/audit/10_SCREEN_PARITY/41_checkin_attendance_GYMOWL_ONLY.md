# Check-in / Attendance — GymOWl ONLY

| Field | Value |
|-------|-------|
| App | GymOWl |
| Explored | 2026-11-28 |
| Evidence | Live UI + REA CDP target list (`admin.gymowl.in`) + Cursor browser (read-only) |
| Side | **GymOWl only** |

## Where “check-in” lives (no dedicated “Check In” sidebar item)

| Surface | Path | What it shows |
|---------|------|----------------|
| Dashboard KPI | Attendance / Absent | Counts for today |
| Live Members | `/report/live-members` | Who is in now: Name & Number, Membership Name/Type, Trainer, **Punch In Time** |
| Present Members | `/members/present` | Segment of members marked present today |
| Attendance Report | `/report/sevenday-attendance-report` | Date range, search, XLS; columns: Name & Number, Plan, Type, Attended/Total Sessions, End Date, Trainer, Last Marked Attendance |
| Biometric devices | `/biometric/list` | Device registry (door/face) |
| Employee Attendance | `/employees/employee-attendance` | Staff timesheets (separate from members) |

## How attendance is created

- Primary path: **door / face biometric punch** (not a front-desk “Check In” button on these screens).
- Live Members / Present / Report are **views of punches**, not a manual mark desk in this inventory.
- No save/delete/SMS/device commands exercised.

## Gaps / not opened

- Manual mark-attendance control (if any) on member profile — not confirmed on this pass.
- Punch-out / live duration columns — not visible on Live Members headers.
