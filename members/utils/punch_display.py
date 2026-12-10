"""Display helpers for PunchLog rows — members, staff/owners, and reader roster names."""

from __future__ import annotations

from typing import Iterable

from django.urls import reverse

from members.models import DevicePinUser, Employee
from members.utils.phone import phone_lookup_candidates, terminal_pin


def find_employee_by_pin(pin: str) -> Employee | None:
    """Resolve ATTLOG PIN to an Employee via mobile / terminal PIN."""
    if not pin:
        return None
    pin_s = str(pin).strip()
    return _employees_by_pin({pin_s}).get(pin_s)


def _employees_by_pin(pins: set[str]) -> dict[str, Employee]:
    """Batch-map PINs to employees (phone-derived terminal PIN)."""
    if not pins:
        return {}
    out: dict[str, Employee] = {}
    employees = list(
        Employee.objects.exclude(phone='')
        .only('pk', 'name', 'phone', 'email', 'job_role', 'job_roles', 'is_active')
    )
    # Index employees by 10-digit pin + phone candidates
    pin_index: dict[str, Employee] = {}
    for emp in employees:
        try:
            emp_pin = terminal_pin(emp.phone)
        except ValueError:
            emp_pin = None
        if emp_pin:
            pin_index.setdefault(emp_pin, emp)
        for cand in phone_lookup_candidates(emp.phone):
            pin_index.setdefault(cand, emp)
            digits = ''.join(ch for ch in cand if ch.isdigit())
            if len(digits) >= 10:
                pin_index.setdefault(digits[-10:], emp)

    for pin in pins:
        pin_s = str(pin).strip()
        emp = pin_index.get(pin_s)
        if not emp:
            for cand in phone_lookup_candidates(pin_s):
                emp = pin_index.get(cand)
                if emp:
                    break
        if emp:
            out[pin_s] = emp
    return out


def enrich_punches_for_display(punches: Iterable, link_staff: bool = True) -> None:
    """
    Attach display fields on each punch:
      display_name, display_kind, display_url, display_badge, is_identified

    kind: member | staff | owner | roster | unmapped
    """
    punches = list(punches)
    if not punches:
        return

    need_pins = {str(p.pin).strip() for p in punches if not getattr(p, 'member_id', None) and p.pin}
    emp_by_pin = _employees_by_pin(need_pins)

    roster_by_pin: dict[str, DevicePinUser] = {}
    still_need = need_pins - set(emp_by_pin)
    if still_need:
        for dpu in DevicePinUser.objects.filter(pin__in=still_need).order_by('-synced_at'):
            pin = str(dpu.pin).strip()
            if pin not in roster_by_pin and (dpu.name or '').strip():
                roster_by_pin[pin] = dpu

    for punch in punches:
        member = getattr(punch, 'member', None)
        if member is not None:
            punch.display_name = member.name
            punch.display_kind = 'member'
            punch.display_badge = ''
            punch.display_url = reverse('members:member_detail', args=[member.pk])
            punch.is_identified = True
            punch.employee = None
            continue

        pin = str(punch.pin or '').strip()
        emp = emp_by_pin.get(pin)
        if emp is not None:
            punch.employee = emp
            punch.display_name = emp.name
            if emp.has_job_role(Employee.JOB_GYM_OWNER):
                punch.display_kind = 'owner'
                punch.display_badge = 'Owner'
            else:
                punch.display_kind = 'staff'
                punch.display_badge = emp.job_roles_display or 'Staff'
            punch.display_url = reverse('members:employee_edit', args=[emp.pk]) if link_staff else ''
            punch.is_identified = True
            continue

        dpu = roster_by_pin.get(pin)
        if dpu is not None:
            punch.employee = None
            punch.display_name = (dpu.name or '').strip()
            punch.display_kind = 'roster'
            punch.display_badge = 'Reader'
            punch.display_url = ''
            punch.is_identified = True
            continue

        punch.employee = None
        punch.display_name = ''
        punch.display_kind = 'unmapped'
        punch.display_badge = 'Unmapped'
        punch.display_url = ''
        punch.is_identified = False
