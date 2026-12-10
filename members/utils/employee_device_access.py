"""Push / block / unblock staff on eSSL readers (PIN = mobile)."""

from __future__ import annotations

from members.models import Employee, GymProfileSettings
from members.utils.device_access import (
    _biodata_cmd_bodies,
    _delete_cmd_body,
    _push_to_all_devices,
    device_commands_live,
    push_member_access,
    queue_raw_command,
)
from members.utils.phone import terminal_pin


def employee_terminal_pin(employee: Employee) -> str:
    try:
        return terminal_pin(employee.phone) or ''
    except ValueError:
        return ''


def _gym_allows_push() -> bool:
    gym = GymProfileSettings.load()
    return bool(gym.allow_push_fingerprint)


def push_employee_to_readers(employee: Employee, *, include_biodata: bool = True) -> int:
    """
    Queue USERINFO (+ optional saved face) for this staff PIN on all active readers.
    Face is usually enrolled later on the machine; include_biodata restores if on file.
    """
    if not _gym_allows_push():
        return 0
    pin = employee_terminal_pin(employee)
    if not pin:
        raise ValueError('Add a valid mobile number before pushing staff to the readers.')
    if not device_commands_live():
        # Still mark unblocked in software when dry-run.
        if employee.is_device_blocked:
            employee.is_device_blocked = False
            employee.save(update_fields=['is_device_blocked', 'updated_at'])
        return 0
    queued = push_member_access(
        pin,
        employee.name or pin,
        linked_log=None,
        include_biodata=include_biodata,
    )
    if employee.is_device_blocked:
        employee.is_device_blocked = False
        employee.save(update_fields=['is_device_blocked', 'updated_at'])
    return queued


def block_employee_from_readers(employee: Employee) -> int:
    """Remove staff from readers (DATA DELETE USERINFO). Keeps any saved face templates."""
    if not _gym_allows_push():
        employee.is_device_blocked = True
        employee.save(update_fields=['is_device_blocked', 'updated_at'])
        return 0
    pin = employee_terminal_pin(employee)
    if not pin:
        raise ValueError('Add a valid mobile number before blocking staff on the readers.')
    employee.is_device_blocked = True
    employee.save(update_fields=['is_device_blocked', 'updated_at'])
    from members.models import DevicePinUser
    DevicePinUser.objects.filter(pin=pin).delete()
    if not device_commands_live():
        return 0
    return _push_to_all_devices(_delete_cmd_body(pin), linked_log=None)


def remove_employee_from_readers(employee: Employee) -> str:
    """
    Staff delete: DATA DELETE USERINFO on every reader and forget saved faces / roster rows.
    A PIN that is also a gym member's door PIN is left alone so the member keeps access.
    Returns a short note for the flash message.
    """
    from members.models import DeviceBioTemplate, DevicePinUser, Member

    pin = employee_terminal_pin(employee)
    if not pin:
        return ''
    from django.db.models import Q

    if Member.all_objects.filter(Q(client_id=pin) | Q(phone__endswith=pin)).exists():
        return ' Kept on Essl: this mobile number is also a gym member’s door PIN.'
    DeviceBioTemplate.objects.filter(pin=pin).delete()
    DevicePinUser.objects.filter(pin=pin).delete()
    if not device_commands_live():
        return ' Removed from Essl records (live push is off).'
    queued = _push_to_all_devices(_delete_cmd_body(pin), linked_log=None)
    return f' Removed from Essl ({queued} reader(s)).'


def unblock_employee_on_readers(employee: Employee) -> int:
    """Restore name (+ saved face if any) on readers after a block."""
    return push_employee_to_readers(employee, include_biodata=True)


def employee_has_saved_face(employee: Employee) -> bool:
    pin = employee_terminal_pin(employee)
    return bool(pin and _biodata_cmd_bodies(pin))
