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
    from members.models import Device, DeviceCommandQueue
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

    if action == DeviceCommandLog.ACTION_BLOCK:
        member.is_device_blocked = True
        member.save(update_fields=['is_device_blocked'])
        # ZAM180-NF: DATA UPDATE user EndTime= confirmed ignored by firmware.
        # Only reliable block = delete user+template from device. Member must re-enroll after unblock.
        cmd_body = _delete_cmd_body(pin) if pin else ''
        from members.models import DeviceBioTemplate, DevicePinUser
        if pin:
            DevicePinUser.objects.filter(pin=pin).delete()
            DeviceBioTemplate.objects.filter(pin=pin).delete()
        default_detail = f'Queued live BLOCK — user deleted from device ({cmd_body[:60]}). Re-enroll needed after unblock.' if live else 'Software block only (DEVICE_COMMANDS_LIVE off)'

    elif action == DeviceCommandLog.ACTION_UNBLOCK:
        member.is_device_blocked = False
        member.save(update_fields=['is_device_blocked'])
        # Unblock = re-enroll user record on device. Member must physically rescan face/fingerprint.
        cmd_body = _enroll_cmd_body(pin, member.name) if pin else ''
        default_detail = f'Queued live UNBLOCK — user re-enrolled on device ({cmd_body[:60]}). Member must rescan face at reader.' if live else 'Software unblock only (DEVICE_COMMANDS_LIVE off)'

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
        cmd_body = _enroll_cmd_body(pin, member.name) if pin else ''
        default_detail = 'Queued live ENROLL to device' if live else 'Software mapping only (DEVICE_COMMANDS_LIVE off)'

    elif action == DeviceCommandLog.ACTION_DELETE:
        # Soft-deactivate any active mapping for this member
        DeviceUserMapping.objects.filter(member=member, is_active=True).update(is_active=False)
        cmd_body = _delete_cmd_body(pin) if pin else ''
        if pin:
            from members.models import DeviceBioTemplate
            DeviceBioTemplate.objects.filter(pin=pin).delete()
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

    # Push wire command to all active devices when live and we have a PIN + command
    if live and pin and cmd_body:
        _push_to_all_devices(cmd_body, log)

    return log
