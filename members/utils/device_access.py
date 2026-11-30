"""Essl/device block + enroll helpers — software flag + command log; no live hardware by default."""

from __future__ import annotations

from django.conf import settings

from members.models import DeviceCommandLog, DeviceUserMapping, Member
from members.utils.device_mapping import ensure_member_device_mapping
from members.utils.phone import terminal_pin


def device_commands_live() -> bool:
    return bool(getattr(settings, 'DEVICE_COMMANDS_LIVE', False))


def _member_pin(member: Member) -> str:
    try:
        return (member.terminal_pin or '') if member.phone else ''
    except Exception:
        return terminal_pin(member.phone) if member.phone else ''


def queue_device_command(
    member: Member,
    *,
    action: str,
    requested_by=None,
    detail: str = '',
) -> DeviceCommandLog:
    """Apply software-layer device state and record a dry-run/queued command.

    Supported actions:
    - BLOCK / UNBLOCK — toggle Member.is_device_blocked
    - ENROLL — ensure active DeviceUserMapping (Add Biometric); no template push

    Live Essl push only when DEVICE_COMMANDS_LIVE=True (off by default).
    """
    pin = _member_pin(member)

    if action == DeviceCommandLog.ACTION_BLOCK:
        member.is_device_blocked = True
        member.save(update_fields=['is_device_blocked'])
        default_detail = (
            'Queued for live Essl adapter'
            if device_commands_live()
            else 'Dry run only — DEVICE_COMMANDS_LIVE is off; software flag updated.'
        )
    elif action == DeviceCommandLog.ACTION_UNBLOCK:
        member.is_device_blocked = False
        member.save(update_fields=['is_device_blocked'])
        default_detail = (
            'Queued for live Essl adapter'
            if device_commands_live()
            else 'Dry run only — DEVICE_COMMANDS_LIVE is off; software flag updated.'
        )
    elif action == DeviceCommandLog.ACTION_ENROLL:
        mapping = ensure_member_device_mapping(
            member,
            source=DeviceUserMapping.SOURCE_MANUAL_LINK,
            user=requested_by,
            activate=True,
        )
        if mapping is None:
            raise ValueError('Cannot set up door PIN: add a phone on the member profile first.')
        pin = mapping.device_user_id or pin
        default_detail = (
            'Queued for live Essl add-user'
            if device_commands_live()
            else 'Software enroll only — PIN mapping ensured; live Add Biometric / fingerprint not sent '
            '(DEVICE_COMMANDS_LIVE is off).'
        )
    else:
        raise ValueError('That door-access action is not supported.')

    live = device_commands_live()
    status = DeviceCommandLog.STATUS_QUEUED if live else DeviceCommandLog.STATUS_DRY_RUN
    note = detail or default_detail
    return DeviceCommandLog.objects.create(
        member=member,
        action=action,
        status=status,
        device_user_id=pin or '',
        detail=note,
        requested_by=requested_by,
    )
