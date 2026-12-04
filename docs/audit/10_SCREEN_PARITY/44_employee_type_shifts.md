# 44 — Employee Type: Full Time / Shift Time

**Session date:** 2026-12-04  
**Status:** ✅ Implemented

---

## GymOWl ONLY

### Edit Employee modal (`/employees/list` → Edit)
- Field **Employee Type*** — dropdown options: **Full Time**, **Shift Time** (`#emp_type`).
- When **Shift Time**:
  - **Shift 1*** — In Time + Out Time (required).
  - **Shift 2** — In Time + Out Time (optional).
- When **Full Time**: shift time blocks are not used for scheduling (type alone).

### Employee Attendance (`/employees/employee-attendance`)
- Tabs: Attendance Log, Manual Attendance.
- Filters: Select Trainer, **Select Shift**, date from/to, Search.
- Columns: Name, Mobile Number, Employee, **Shift**, In Time, Out Time, Total Hours, Date.
- Actions: Generate XLS Report, Generate Multiple Log.

---

## SHG ONLY (before)

- Shift 1 / Shift 2 times always visible on employee form — **no Employee Type**.
- Employee Attendance = `/members/staff/shifts/` manual timesheet (date, staff, in/out, duration).
- No Full Time vs Shift Time filter or column; Excel export has shift times only.

---

## Gaps to close

| Gap | Plan |
|-----|------|
| Employee Type Full Time / Shift Time | Add `employee_type` on Employee |
| Conditional shift UI | Show Shift 1/2 only when Shift Time; require Shift 1 |
| List / export / attendance | Show type; filter; export column; prefill shift log from defaults |
| Analytics | Shift list summary counts Full Time vs Shift Time staff + hours |

---

## Post-implement verification

- Migration `0071_employee_employee_type` applied (backfill: existing shift windows → Shift Time).
- Form: Employee type Full Time / Shift Time; Shift 1 required when Shift Time; Full Time clears windows.
- Staff list Type column; Employee Attendance filter + analytics cards; shift form prefill / Use Shift 1|2.
- Excel Employees DB includes `employee_type`.
- Tests: `test_employee_type_shifts` OK.
