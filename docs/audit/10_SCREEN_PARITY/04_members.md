# Screen 04 — Members

| Field | Value |
|---|---|
| GymOWl path | `/members/list?member_type=all` |
| SHG path | `/members/` |
| Explored date | 2026-11-24 |
| Status | Closed |

## GymOWl inventory

- Segments: All, Active, Upcoming, Past, Today's Attendance, Absentees, Birthday, Anniversary
- Search, Apply/Clear, Generate XLS
- Row menu: View Profile, Vaccination, Add Note, Schedule Followup

## SHG inventory (post-implement)

- Segment strip: All, Active, Renewal, Past/Expired, Dues, Today's Attendance, Birthday
- Rich filters (plan, series, GP/PP, gender, birthday, sort)
- Row: View Profile, Edit, More menu (Followup via CRM, Add Note → detail), WhatsApp
- Add Member wizard; bulk email; Excel via dashboard OTP flow

## Feature matrix

| ID | Feature | Result |
|---|---|---|
| MEM-SEG | Segment tabs | closed |
| MEM-ROW | View / Followup / Note menu | closed (vaccination deferred) |
| MEM-XLS | List XLS button | partial — export via existing Excel/OTP + sales hub link |
| MEM-ANN | Anniversary | deferred |

## Post-implement verification

GymOWl members list vs SHG `/members/` — segments and row menu aligned for daily ops. Vaccination/anniversary deferred.

### Ready for next screen?

- [x] Yes
