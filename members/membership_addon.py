"""Complimentary add-on days/months for an existing membership period (no payment)."""

from __future__ import annotations

from datetime import timedelta
from typing import Literal

from dateutil.relativedelta import relativedelta

from members.models import MemberMembership

Unit = Literal['days', 'months']


def apply_addon_days(
    membership: MemberMembership,
    quantity: int,
    unit: Unit = 'days',
    remark: str = '',
) -> dict:
    """Extend end_date and bump add_on_days. Returns before/after snapshot."""
    if quantity < 1:
        raise ValueError('Add-on quantity must be at least 1.')
    if not membership.end_date:
        raise ValueError('Membership has no end date to extend.')

    before = {
        'end_date': membership.end_date.isoformat(),
        'add_on_days': int(membership.add_on_days or 0),
    }
    old_end = membership.end_date
    if unit == 'months':
        new_end = old_end + relativedelta(months=quantity)
        days_added = (new_end - old_end).days
        label = f'{quantity} month{"s" if quantity != 1 else ""}'
    else:
        days_added = quantity
        new_end = old_end + timedelta(days=quantity)
        label = f'{quantity} day{"s" if quantity != 1 else ""}'

    membership.end_date = new_end
    membership.add_on_days = int(membership.add_on_days or 0) + days_added
    note_line = f'Add-on +{label} ({days_added} calendar days) → end {new_end.isoformat()}.'
    if remark:
        note_line = f'{note_line} Remark: {remark.strip()}'
    membership.notes = ((membership.notes or '').strip() + '\n' + note_line).strip()
    membership.save(update_fields=['end_date', 'add_on_days', 'notes'])
    membership.refresh_status(save=True)

    try:
        from members.utils.scheduled_blocks import schedule_block_for_membership
        schedule_block_for_membership(membership)
    except Exception:
        pass

    # If doors were blocked for expiry and this extension makes the period active again,
    # restore name + saved face (same contract as renew).
    try:
        from django.utils import timezone as dj_tz
        from members.models import DeviceCommandLog, GymProfileSettings
        from members.utils.device_access import queue_device_command

        member = membership.member
        gym = GymProfileSettings.load()
        member.refresh_from_db(fields=['is_device_blocked'])
        today = dj_tz.localdate()
        period_active = (
            membership.status == MemberMembership.STATUS_ACTIVE
            and membership.start_date
            and membership.end_date
            and membership.start_date <= today <= membership.end_date
            and not membership.is_suspended
            and not membership.transferred_to_id
        )
        if (
            gym.allow_push_fingerprint
            and member.is_device_blocked
            and member.terminal_pin
            and period_active
        ):
            queue_device_command(
                member,
                action=DeviceCommandLog.ACTION_UNBLOCK,
                detail='auto: add-on days restored active membership',
            )
    except Exception:
        pass

    return {
        'before': before,
        'after': {
            'end_date': membership.end_date.isoformat(),
            'add_on_days': membership.add_on_days,
            'days_added': days_added,
            'label': label,
        },
        'note_line': note_line,
    }


def remove_addon_days(membership: MemberMembership) -> dict:
    """Remove all tracked add-on days from end_date and reset counter."""
    days = int(membership.add_on_days or 0)
    before = {
        'end_date': membership.end_date.isoformat() if membership.end_date else None,
        'add_on_days': days,
    }
    if days and membership.end_date:
        membership.end_date = membership.end_date - timedelta(days=days)
    membership.add_on_days = 0
    note_line = f'Removed add-on days ({days}).'
    if membership.end_date:
        note_line += f' End date → {membership.end_date.isoformat()}.'
    membership.notes = ((membership.notes or '').strip() + '\n' + note_line).strip()
    membership.save(update_fields=['end_date', 'add_on_days', 'notes'])
    membership.refresh_status(save=True)

    try:
        from members.utils.scheduled_blocks import schedule_block_for_membership
        schedule_block_for_membership(membership)
    except Exception:
        pass

    # Removing add-on can push end_date into the past — block doors like edit-to-past.
    try:
        from django.utils import timezone as dj_tz
        from members.models import DeviceCommandLog, GymProfileSettings
        from members.utils.device_access import queue_device_command

        member = membership.member
        gym = GymProfileSettings.load()
        member.refresh_from_db(fields=['is_device_blocked'])
        if (
            gym.allow_push_fingerprint
            and gym.auto_block_on_expiry
            and membership.status == MemberMembership.STATUS_EXPIRED
            and not member.is_device_blocked
            and member.terminal_pin
        ):
            queue_device_command(
                member,
                action=DeviceCommandLog.ACTION_BLOCK,
                detail='auto: add-on removed — membership now expired',
            )
        elif (
            gym.allow_push_fingerprint
            and membership.status == MemberMembership.STATUS_ACTIVE
            and membership.end_date
            and membership.end_date >= dj_tz.localdate()
            and member.is_device_blocked
            and member.terminal_pin
        ):
            # Unlikely after a shorten, but keep schedule/door state consistent.
            pass
    except Exception:
        pass

    return {'before': before, 'after': {
        'end_date': membership.end_date.isoformat() if membership.end_date else None,
        'add_on_days': 0,
        'days_removed': days,
    }, 'note_line': note_line}
