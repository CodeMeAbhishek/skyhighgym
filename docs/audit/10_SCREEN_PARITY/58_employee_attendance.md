# 58 — Employee Attendance

**Session date:** 2026-12-13  
**Status:** ready to deploy with the employee attendance release

---

## GymOWl ONLY

Screen: Team → Employee Attendance, `/employees/employee-attendance`.

- Heading: Employee Attendance Management.
- Two cards: **Attendance Log** (count of rows for the current filter) and **Manual Attendance** (`/employees/manual-employee-attendance`).
- Attendance Log opens with count **0** and an empty table until a date range is applied.
- Filters: **Select Trainer** (staff names), **Select Shift** (Full Time, Shift Time), two date fields with placeholder `dd-mm-yyyy` and a calendar (month + year), **Apply**, **Clear**.
- **Search** box filters by name or number.
- Actions: **Generate XLS Report** (exports the current filtered log; GymOWl asks for an OTP before download) and **Generate Multiple Log** (modal: Select Month, Select Year, multi-select employees; then OTP, then Download Report).
- Table **Employee Attendance** columns: Name, Mobile Number, Employee, Shift, In Time, Out Time, Total Hours, Date.
- Shift cell shows the scheduled windows, for example `06:30 AM => 12:30 PM,04:00 PM => 09:30 PM`.
- In Time and Out Time include date and clock time. Total Hours is written as `N hours M Minutes`. Date is `dd-mm-yyyy`.
- Pagination: Previous / Next, page numbers, Rows per page 5 / 10 / 20 / 50.
- With range 2024-01-01 to 2026-12-13 the log count was 5011. November–13 Dec 2026 showed 205 rows; 1–13 Dec 2026 showed 0. Latest visible day on this pass was 24-11-2026.
- Manual Attendance card count was 15. Table columns: Emp ID, Emp Name, Mobile Number, and **Punch In** / **Punch Out** per row. Three pages of 5. No date filter or download on that tab.
- No save, delete, punch, or OTP send was performed.

---

## SHG ONLY

Screen: Team → Employee Attendance, `/members/staff/shifts/`. Documented path `/members/staff/attendance/` returns 404.

- Heading: Employee Attendance. Subtitle describes a staff timesheet (clock in / out).
- **Record shift** opens `/members/staff/shifts/add/` (Staff, Date, Clock in, Clock out, Notes, Save, Cancel).
- Summary cards: Hours in range, Shift Time logs, Full Time logs, Active staff (FT / ST). Live values were 0, 0, 0, and 3 / 6.
- Filters already present: From, To (default last 14 days, shown as `30-11-2026` to `13-12-2026`), Staff, Employee type (All / Full Time / Shift Time), **Go**.
- Table columns: Date, Staff, Type, In, Out, Duration, Notes, Edit.
- Live table text: **No shifts in this range.** `StaffShift` count on the live database is 0.
- Door punches for staff phones exist (about 3040 rows; latest staff punch on 12-12-2026) and are not listed on this page.
- No Search box.
- No download for one staff member and no download for multiple staff.
- No Attendance Log / Manual Attendance cards.

---

## Gaps to close

| Gap | Plan |
|-----|------|
| Employee attendance not showing | List door punches matched to staff phone PINs, one row per staff per day |
| Date filter used for showing and download | Keep From / To, apply them to the punch list and to both downloads |
| Download single attendance | Download the selected staff member’s attendance for the date range |
| Download multiple attendance | Download attendance for several selected staff, or all staff when none are picked, for the date range |
| Search | Filter the list by staff name or mobile |
| Documented attendance URL | Serve the same screen at `/members/staff/attendance/` |

Manual **Record shift** stays available. Recorded shifts remain listed under Manual attendance so existing timesheet rows still show.

---

## Post-implement verification

GymOWl Employee Attendance was opened again. Attendance Log still offers date Apply/Clear, Search, Generate XLS Report, and Generate Multiple Log. The November–13 Dec 2026 range still reports 205 log rows.

SHG `/members/staff/shifts/` and `/members/staff/attendance/` now list door punches grouped by staff and day.

| Gap | Result |
|-----|--------|
| Employee attendance not showing | Closed. Default last 14 days showed 68 log rows, including 12-12-2026 punches. |
| Date filter | Closed. 01-12-2026 to 13-12-2026 showed 62 rows. Staff + search for Sachin in that range showed 11 rows. A range with no punches shows “No employee attendance in this range.” |
| Download single attendance | Closed for owners (OTP). Desk staff must not see download buttons; URL returns 403. |
| Download multiple attendance | Same owner + OTP gate as other sheet exports. |
| Search | Closed. Search `Yash` kept Yash Patel rows and hid Sachin Pathare’s mobile. |
| Documented attendance URL | Closed. `/members/staff/attendance/` returns the same screen. |

Record shift still opens and Cancel returns to the list. Clear returns to the default date range.

Tests: `members.tests.test_employee_attendance_log`, `test_phase5_staff`, `test_employee_type_shifts`, and `test_rbac_ssot_gaps` passed.

After the first local pass, the extra staff dropdown, checkbox list, and per-row Download buttons were removed. Single download uses the Staff filter. Multiple download exports everyone matching the current dates, shift, and search.

### Follow-up (2026-12-13) — owner export + StaffShift SSOT

- Download buttons use `can_owner_export` / `gate_owner_otp_file_export` (same as sales reports).
- Access Control no longer has an **Export** column; save forces `export: False`.
- Page + sidebar: **StaffShift.view** only (Employee.view no longer unlocks attendance).

### Follow-up (2026-12-15) — GymOWl session rows

- List + Excel downloads emit **one row per worked session** (split when consecutive punches are ≥3 hours apart), matching GymOWl’s morning/evening layout.
- In/Out/Total Hours are per session only (no more first-punch→last-punch day collapse).
- Hours still come only from SHG `PunchLog`; missing reader history is not invented from GymOWl exports.

This change is committed for deploy with the employee attendance release.
