# Check-in / Attendance — SHG ONLY

| Field | Value |
|-------|-------|
| App | SHG |
| Explored | 2026-11-28 |
| Paths | `/members/attendance/`, `/members/attendance/live/`, `/members/punches/unmapped/` |
| Evidence | Live UI + REA CDP on local Chrome (`127.0.0.1:8000`) |
| Side | **SHG only** |

## Sidebar — Attendance

| Item | Path |
|------|------|
| Overview | `/members/attendance/` |
| Live check-ins | `/members/attendance/live/` |
| Leaders | `/members/attendance/leaders/` |
| Unlinked check-ins | `/members/punches/unmapped/` |
| Attendance Report (Reports) | `/members/reports/attendance/` |
| Employee Attendance | under Business Setting |

## Live punch feed (observed)

- Title: **Live punch feed**
- Copy: “Newest biometric punches first — **no manual marking**.”
- Controls: Refresh, date + Show day, link to Unmapped PINs
- KPIs: punches shown, mapped, unmapped in feed, unmapped today
- Table: **Time | Member | Verify | Device PIN**
- Sample: many rows **Unmapped** + face + 10-digit PIN; some mapped (e.g. Shantanu Chauhan)

## Overview hub

- Today’s biometric snapshot; links to unmapped, report, live feed, leaders.

## How attendance is created

- Biometric punch ingest → `PunchLog` / attendance records
- Mapped when `DeviceUserMapping` matches Device PIN (usually 10-digit mobile)
- Unmapped punches stay on Unlinked check-ins until staff links PIN → member
