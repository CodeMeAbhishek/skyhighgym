"""Essl/device block + enroll helpers — software flag + command log + live ADMS push."""

from __future__ import annotations

from django.conf import settings

from members.models import DeviceCommandLog, DeviceUserMapping, Member


def device_commands_live() -> bool:
    return bool(getattr(settings, 'DEVICE_COMMANDS_LIVE', False))


def _member_pin(member: Member) -> str:
    try:
        return (member.terminal_pin or '') if member.phone else ''
    except Exception:
        from members.utils.phone import terminal_pin
        return terminal_pin(member.phone) if member.phone else ''


def _next_cmd_id(device) -> int:
    """Next monotonically-increasing cmd_id for a specific device."""
    from members.models import DeviceCommandQueue
    last = DeviceCommandQueue.objects.filter(device=device).order_by('-cmd_id').values_list('cmd_id', flat=True).first()
    return (last + 1) if last else 1


def queue_raw_command(device, cmd_body: str, linked_log: DeviceCommandLog | None = None):
    """Append one ADMS command to a device's queue; served on its next getrequest poll."""
    from django.db import transaction
    from members.models import Device, DeviceCommandQueue, DevicePinUser
    # Single-PIN roster queries: clear that PIN first so a deleted user does not linger
    # when the reader answers with an empty OPERLOG.
    if cmd_body.startswith('DATA QUERY USERINFO PIN='):
        pin = cmd_body.split('PIN=', 1)[1].split('\t', 1)[0].strip()
        if pin:
            DevicePinUser.objects.filter(device_sn=device.serial_number, pin=pin).delete()
    with transaction.atomic():
        # Lock device row so concurrent callers can't race on the same cmd_id.
        Device.objects.select_for_update().get(pk=device.pk)
        return DeviceCommandQueue.objects.create(
            device=device,
            cmd_id=_next_cmd_id(device),
            cmd_body=cmd_body,
            linked_log=linked_log,
        )


def request_reader_roster(device) -> None:
    """
    Ask a reader to upload its full user list (arrives as table=OPERLOG 'USER ...' lines).

    The stored roster is cleared first so users removed on the reader don't linger.
    """
    from members.models import DevicePinUser
    DevicePinUser.objects.filter(device_sn=device.serial_number).delete()
    queue_raw_command(device, 'DATA QUERY USERINFO')


def request_punch_reupload(device, hours: int = 24) -> None:
    """Ask a reader to re-send its punches for the last `hours`; already-ingested punches are skipped."""
    from datetime import timedelta

    from django.utils import timezone
    end = timezone.localtime()  # reader clocks run on local time (IST)
    start = end - timedelta(hours=hours)
    fmt = '%Y-%m-%d %H:%M:%S'
    queue_raw_command(device, f'DATA QUERY ATTLOG StartTime={start.strftime(fmt)}\tEndTime={end.strftime(fmt)}')


def _push_to_all_devices(cmd_body: str, linked_log: DeviceCommandLog) -> int:
    """Queue cmd_body to all active devices. Returns number of devices queued."""
    from members.models import Device
    queued = 0
    for device in Device.objects.filter(is_active=True):
        queue_raw_command(device, cmd_body, linked_log)
        queued += 1
    return queued


def _enroll_cmd_body(pin: str, name: str) -> str:
    """New member or restore after hard-delete — TimeZone=1 grants access."""
    name_safe = (name or '').replace('\t', ' ')[:50]
    return f'DATA UPDATE USERINFO PIN={pin}\tName={name_safe}\tPrivilege=0\tPassword=\tCard=\tGroupID=1\tTimeZone=1\tVerifyStyle=0'


def _delete_cmd_body(pin: str) -> str:
    """Hard remove — phone change, member deleted. Wipes user record and biometric from device."""
    return f'DATA DELETE USERINFO PIN={pin}'


def _biodata_cmd_bodies(pin: str) -> list[str]:
    """Distinct DATA UPDATE BIODATA commands for every stored template of this PIN."""
    from members.models import DeviceBioTemplate

    bodies: list[str] = []
    seen: set[str] = set()
    for raw in DeviceBioTemplate.objects.filter(pin=pin).values_list('raw_line', flat=True):
        line = (raw or '').strip()
        if not line:
            continue
        body = line if line.startswith('DATA UPDATE BIODATA') else f'DATA UPDATE BIODATA {line}'
        if body in seen:
            continue
        seen.add(body)
        bodies.append(body)
    return bodies


def push_member_access(
    pin: str,
    name: str,
    linked_log: DeviceCommandLog | None = None,
    *,
    devices=None,
    include_biodata: bool = True,
) -> int:
    """
    Queue USERINFO (+ optional saved faces) to one or all active devices.
    Returns number of queue rows created.
    """
    from members.models import Device

    targets = list(devices) if devices is not None else list(Device.objects.filter(is_active=True))
    cmds = [_enroll_cmd_body(pin, name)]
    if include_biodata:
        cmds.extend(_biodata_cmd_bodies(pin))
    queued = 0
    for device in targets:
        for cmd in cmds:
            queue_raw_command(device, cmd, linked_log)
            queued += 1
    return queued


def clear_pin_local_state(pin: str) -> None:
    """Forget SHG-side roster + saved faces for a PIN (permanent remove / phone change)."""
    if not pin:
        return
    from members.models import DeviceBioTemplate, DevicePinUser

    DeviceBioTemplate.objects.filter(pin=pin).delete()
    DevicePinUser.objects.filter(pin=pin).delete()


def remove_member_from_readers(
    member: Member,
    *,
    requested_by=None,
    detail: str = '',
    record_log: bool = True,
) -> DeviceCommandLog | None:
    """
    Cancel expiry blocks and, when configured, queue DATA DELETE USERINFO to every
    reader. Safe from UI, admin, shell, and Member pre_delete.

    When called from pre_delete, pass record_log=False: Django's deletion collector
    has already run, so a new DeviceCommandLog would be orphaned (not cascade-deleted).
    """
    from members.models import Device, DeviceUserMapping, GymProfileSettings
    from members.utils.scheduled_blocks import cancel_scheduled_blocks

    cancel_scheduled_blocks(member, reason=detail or 'member removed from software')
    gym = GymProfileSettings.load()
    pin = _member_pin(member)
    if not (gym.allow_push_fingerprint and gym.auto_remove_on_member_delete and pin):
        return None

    if record_log:
        return queue_device_command(
            member,
            action=DeviceCommandLog.ACTION_DELETE,
            requested_by=requested_by,
            detail=detail or f'auto: member removed from software (PIN {pin})',
        )

    # pre_delete / collector-safe path: no DeviceCommandLog row.
    DeviceUserMapping.objects.filter(member=member, is_active=True).update(is_active=False)
    clear_pin_local_state(pin)
    if device_commands_live():
        body = _delete_cmd_body(pin)
        for device in Device.objects.filter(is_active=True):
            queue_raw_command(device, body, None)
    return None


def queue_device_command(
    member: Member,
    *,
    action: str,
    requested_by=None,
    detail: str = '',
) -> DeviceCommandLog:
    """
    Apply software-layer device state, write a DeviceCommandLog, and (when
    DEVICE_COMMANDS_LIVE=True) queue the ADMS wire command to DeviceCommandQueue
    so the device picks it up on its next getrequest poll.

    Supported actions: BLOCK, UNBLOCK, ENROLL, DELETE
    """
    from members.utils.device_mapping import ensure_member_device_mapping

    pin = _member_pin(member)
    live = device_commands_live()
    push_access = False
    include_biodata = True
    cmd_body = ''

    if action == DeviceCommandLog.ACTION_BLOCK:
        member.is_device_blocked = True
        member.save(update_fields=['is_device_blocked'])
        # ZAM180-NF ignores Expires/EndDatetime. Only DATA DELETE USERINFO refuses the door.
        # Keep DeviceBioTemplate so Restore can put the face back without a re-scan.
        cmd_body = _delete_cmd_body(pin) if pin else ''
        from members.models import DevicePinUser
        if pin:
            DevicePinUser.objects.filter(pin=pin).delete()
        default_detail = (
            f'Queued live BLOCK — removed from readers ({cmd_body[:60]}). Saved face kept for restore.'
            if live else 'Software block only (DEVICE_COMMANDS_LIVE off)'
        )

    elif action == DeviceCommandLog.ACTION_UNBLOCK:
        member.is_device_blocked = False
        member.save(update_fields=['is_device_blocked'])
        push_access = bool(pin)
        include_biodata = True
        has_face = bool(pin and _biodata_cmd_bodies(pin))
        if live and pin:
            default_detail = (
                f'Queued live UNBLOCK — name + saved face restored on readers (PIN={pin}).'
                if has_face else
                f'Queued live UNBLOCK — name restored on readers (PIN={pin}). No saved face; member must scan once.'
            )
        else:
            default_detail = 'Software unblock only (DEVICE_COMMANDS_LIVE off)'

    elif action == DeviceCommandLog.ACTION_ENROLL:
        mapping = ensure_member_device_mapping(
            member,
            source=DeviceUserMapping.SOURCE_MANUAL_LINK,
            user=requested_by,
            activate=True,
        )
        if mapping is None:
            raise ValueError('Cannot enroll: add a phone number on the member profile first.')
        pin = mapping.device_user_id or pin
        push_access = bool(pin)
        include_biodata = True
        default_detail = 'Queued live ENROLL to device' if live else 'Software mapping only (DEVICE_COMMANDS_LIVE off)'

    elif action == DeviceCommandLog.ACTION_DELETE:
        # Soft-deactivate any active mapping for this member
        DeviceUserMapping.objects.filter(member=member, is_active=True).update(is_active=False)
        cmd_body = _delete_cmd_body(pin) if pin else ''
        if pin:
            clear_pin_local_state(pin)
        default_detail = 'Queued live DELETE to device' if live else 'Software mapping deactivated (DEVICE_COMMANDS_LIVE off)'

    else:
        raise ValueError(f'Unsupported device action: {action}')

    status = DeviceCommandLog.STATUS_QUEUED if live else DeviceCommandLog.STATUS_DRY_RUN
    log = DeviceCommandLog.objects.create(
        member=member,
        action=action,
        status=status,
        device_user_id=pin or '',
        detail=detail or default_detail,
        requested_by=requested_by,
    )

    if live and pin:
        if push_access:
            push_member_access(pin, member.name, log, include_biodata=include_biodata)
        elif cmd_body:
            _push_to_all_devices(cmd_body, log)

    return log
