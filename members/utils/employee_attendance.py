"""Employee attendance rows from door punches, grouped by staff and local date."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from io import BytesIO

from django.utils import timezone
from openpyxl import Workbook

from members.models import Employee, PunchLog
from members.utils.employee_device_access import employee_terminal_pin


EXPORT_HEADERS = [
    'Name',
    'Mobile Number',
    'Employee',
    'Shift',
    'In Time',
    'Out Time',
    'Total Hours',
    'Date',
]


def _clock(value: time | None) -> str:
    if not value:
        return ''
    return value.strftime('%I:%M %p')


def shift_label(employee: Employee) -> str:
    parts = []
    for start, end in (
        (employee.shift1_in_time, employee.shift1_out_time),
        (employee.shift2_in_time, employee.shift2_out_time),
    ):
        if start and end:
            parts.append(f'{_clock(start)} => {_clock(end)}')
        elif start:
            parts.append(_clock(start))
    if parts:
        return ','.join(parts)
    return employee.get_employee_type_display()


# A gap this long is the break between shifts, not time spent at the gym.
_SHIFT_BREAK = timedelta(hours=3)


def _hours_label(minutes: int) -> str:
    if minutes <= 0:
        return ''
    hours, mins = divmod(minutes, 60)
    return f'{hours} hours {mins} Minutes'


def _sessions(times) -> list[tuple]:
    """Split punches into worked sessions wherever consecutive punches are ≥3h apart.

    Returns list of (session_start, session_end, minutes). A single-punch session has
    start == end and minutes 0.
    """
    ordered = sorted(times)
    if not ordered:
        return []
    out: list[tuple] = []
    session_start = ordered[0]
    previous = ordered[0]
    for current in ordered[1:]:
        if current - previous >= _SHIFT_BREAK:
            minutes = int((previous - session_start).total_seconds() // 60)
            out.append((session_start, previous, minutes))
            session_start = current
        previous = current
    minutes = int((previous - session_start).total_seconds() // 60)
    out.append((session_start, previous, minutes))
    return out


def _worked_minutes(times) -> int:
    return sum(minutes for start, end, minutes in _sessions(times) if end > start)


def _stamp(value) -> str:
    local = timezone.localtime(value)
    return local.strftime('%d-%m-%Y %I:%M %p')


def employee_pin_map(employees) -> dict[str, Employee]:
    mapping: dict[str, Employee] = {}
    for employee in employees:
        pin = employee_terminal_pin(employee)
        if pin:
            mapping.setdefault(pin, employee)
        digits = ''.join(ch for ch in (employee.phone or '') if ch.isdigit())
        if len(digits) >= 10:
            mapping.setdefault(digits[-10:], employee)
    return mapping


def build_attendance_rows(
    *,
    date_from: date | None,
    date_to: date | None,
    employee_id: str = '',
    emp_type: str = '',
    query: str = '',
    employee_ids: list[int] | None = None,
) -> list[dict]:
    employees = list(Employee.objects.all().order_by('name'))
    if employee_id.isdigit():
        employees = [e for e in employees if e.pk == int(employee_id)]
    if employee_ids:
        wanted = set(employee_ids)
        employees = [e for e in employees if e.pk in wanted]
    if emp_type in (Employee.EMPLOYEE_TYPE_FULL_TIME, Employee.EMPLOYEE_TYPE_SHIFT_TIME):
        employees = [e for e in employees if e.employee_type == emp_type]

    needle = (query or '').strip().lower()
    if needle:
        digits = ''.join(ch for ch in needle if ch.isdigit())
        employees = [
            e for e in employees
            if needle in (e.name or '').lower()
            or (digits and digits in ''.join(ch for ch in (e.phone or '') if ch.isdigit()))
        ]

    pin_map = employee_pin_map(employees)
    if not pin_map:
        return []

    punches = PunchLog.objects.filter(pin__in=list(pin_map)).order_by('punched_at')
    if date_from:
        start = timezone.make_aware(
            datetime.combine(date_from, time.min),
            timezone.get_current_timezone(),
        )
        punches = punches.filter(punched_at__gte=start)
    if date_to:
        end = timezone.make_aware(
            datetime.combine(date_to + timedelta(days=1), time.min),
            timezone.get_current_timezone(),
        )
        punches = punches.filter(punched_at__lt=end)

    grouped: dict[tuple[int, date], list] = defaultdict(list)
    for punch in punches.iterator():
        employee = pin_map.get(str(punch.pin).strip())
        if employee is None:
            digits = ''.join(ch for ch in str(punch.pin) if ch.isdigit())
            employee = pin_map.get(digits[-10:] if len(digits) >= 10 else digits)
        if employee is None:
            continue
        local_day = timezone.localtime(punch.punched_at).date()
        grouped[(employee.pk, local_day)].append((employee, punch))

    rows = []
    for (emp_pk, local_day), items in grouped.items():
        employee = items[0][0]
        times = [item[1].punched_at for item in items]
        pin = employee_terminal_pin(employee) or ''
        date_label = local_day.strftime('%d-%m-%Y')
        shift = shift_label(employee)
        for session_start, session_end, minutes in _sessions(times):
            has_out = session_end > session_start
            rows.append({
                'employee_id': emp_pk,
                'name': employee.name,
                'mobile': pin,
                'shift': shift,
                'in_time': _stamp(session_start),
                'out_time': _stamp(session_end) if has_out else '',
                'total_hours': _hours_label(minutes) if has_out else '',
                'date': date_label,
                'work_date': local_day,
                'session_start': session_start,
                'minutes': minutes if has_out else 0,
                'employee_type': employee.employee_type,
            })
    # Newest day first; within a day later session (evening) above morning — GymOWl-style.
    rows.sort(
        key=lambda row: (row['work_date'], row['name'], row['session_start']),
        reverse=True,
    )
    return rows


def attendance_workbook(rows: list[dict]) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = 'Employee Attendance'
    sheet.append(EXPORT_HEADERS)
    for row in rows:
        sheet.append([
            row['name'],
            row['mobile'],
            row['employee_id'],
            row['shift'],
            row['in_time'],
            row['out_time'],
            row['total_hours'],
            row['date'],
        ])
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()
