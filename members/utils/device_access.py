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


def _push_to_all_devices(cmd_body: str, linked_log: DeviceCommandLog) -> int:
    """Queue cmd_body to all active devices. Returns number of devices queued."""
    from django.db import transaction
    from members.models import Device, DeviceCommandQueue
    queued = 0
    for device in Device.objects.filter(is_active=True):
        with transaction.atomic():
            # Lock device row so concurrent callers can't race on the same cmd_id.
            Device.objects.select_for_update().get(pk=device.pk)
            last = DeviceCommandQueue.objects.filter(device=device).order_by('-cmd_id').values_list('cmd_id', flat=True).first()
            DeviceCommandQueue.objects.create(
                device=device,
                cmd_id=(last + 1) if last else 1,
                cmd_body=cmd_body,
                linked_log=linked_log,
            )
            queued += 1
    return queued


def _enroll_cmd_body(pin: str, name: str) -> str:
    """New member or restore after hard-delete — TimeZone=1 grants access."""
    name_safe = (name or '').replace('\t', ' ')[:50]
    return f'DATA UPDATE USERINFO PIN={pin}\tName={name_safe}\tPrivilege=0\tPassword=\tCard=\tGroupID=1\tTimeZone=1\tVerifyStyle=0'


def _disable_cmd_body(pin: str, name: str) -> str:
    """Block/freeze — TimeZone=0 means 'no schedule assigned' on ZAM180 firmware.
    With Expiration Rule ON on the device, TimeZone=0 triggers 'Access Denied'.
    GroupID=0 removes the user from all access groups."""
    name_safe = (name or '').replace('\t', ' ')[:50]
    return f'DATA UPDATE USERINFO PIN={pin}\tName={name_safe}\tPrivilege=0\tPassword=\tCard=\tGroupID=0\tTimeZone=0\tVerifyStyle=0'


def _enable_cmd_body(pin: str, name: str) -> str:
    """Restore user record after DELETE-based block. WARNING: biometric template was wiped
    by the DELETE command and must be re-enrolled physically at the device before scanning works."""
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
        # DELETE removes user record + biometric template → device shows "No Match" on scan.
        # UPDATE with TimeZone=0 does NOT block on ZAM180 firmware (TZ=0 = unrestricted).
        cmd_body = _delete_cmd_body(pin) if pin else ''
        default_detail = f'Queued live BLOCK/DELETE ({cmd_body[:60]})' if live else 'Software block only (DEVICE_COMMANDS_LIVE off)'
        # Proactively remove stale DevicePinUser rows — the DELETE will wipe them from device.
        if pin:
            from members.models import DevicePinUser
            DevicePinUser.objects.filter(pin=pin).delete()

    elif action == DeviceCommandLog.ACTION_UNBLOCK:
        member.is_device_blocked = False
        member.save(update_fields=['is_device_blocked'])
        # Restores user record on device. NOTE: BLOCK sent DATA DELETE which wiped the biometric
        # template — member must re-enroll face/fingerprint at the physical reader after unblocking.
        cmd_body = _enable_cmd_body(pin, member.name) if pin else ''
        default_detail = f'Queued live UNBLOCK ({cmd_body[:60]}) — member must re-enroll biometrics at reader' if live else 'Software unblock only (DEVICE_COMMANDS_LIVE off)'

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
