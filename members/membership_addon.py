"""Complimentary add-on days/months for an existing membership period (no payment)."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Literal

from dateutil.relativedelta import relativedelta

from members.models import MemberMembership

Unit = Literal['days', 'months']

_IMPORTED_ADDON_RE = re.compile(r'Add-on days \(imported\):\s*(\d+)', re.IGNORECASE)

# Lines written by apply/remove/import addon — still stored on membership.notes,
# but hidden from the memberships table Remark column.
_ADDON_UI_LOG_RE = re.compile(
    r'(?i)^\s*('
    r'Add-on\b'
    r'|Removed add-on'
    r'|No SHG add-on'
    r'|Add-on days\s*\(imported\)'
    r')'
)


def is_addon_note_line(line: str) -> bool:
    """True when a notes line is an add/remove/import add-on log entry."""
    return bool(_ADDON_UI_LOG_RE.match((line or '').strip()))


def membership_remark_for_display(notes: str | None) -> str:
    """
    UI Remark: last non–add-on, non–GymOWl-audit change only.

    Full ``membership.notes`` (including every add-on / import line) stays in
    the DB; this only chooses what the memberships table shows.
    """
    if not notes:
        return ''
    from members.utils.client_notes import humanize_membership_remark_line
    from members.utils.gymowl_notes import is_gymowl_audit_note_line

    kept = [
        humanize_membership_remark_line(ln)
        for ln in str(notes).splitlines()
        if ln.strip()
        and not is_addon_note_line(ln)
        and not is_gymowl_audit_note_line(ln)
    ]
    kept = [ln for ln in kept if ln]
    return kept[-1] if kept else ''


def imported_addon_baseline(membership: MemberMembership) -> int:
    """
    GymOWl import stores add_on_days that are already baked into end_date.
    Remove must not strip those again (Nishma #1179: Remove 98 pulled end to Sep
    instead of undoing only the SHG +50 back to the imported Nov end).
    """
    notes = membership.notes or ''
    match = _IMPORTED_ADDON_RE.search(notes)
    if not match:
        return 0
    try:
        return max(0, int(match.group(1)))
    except (TypeError, ValueError):
        return 0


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
    """
    Remove SHG-applied add-on days from end_date.

    Keeps the GymOWl-imported baseline counter (and those days in end_date).
    If only imported days remain, end_date is unchanged.
    """
    days = int(membership.add_on_days or 0)
    baseline = min(imported_addon_baseline(membership), days)
    removable = max(0, days - baseline)
    before = {
        'end_date': membership.end_date.isoformat() if membership.end_date else None,
        'add_on_days': days,
    }
    if removable and membership.end_date:
        membership.end_date = membership.end_date - timedelta(days=removable)
    membership.add_on_days = baseline
    if removable:
        note_line = (
            f'Removed add-on days ({removable})'
            + (f'; kept imported baseline {baseline}' if baseline else '')
            + '.'
        )
    else:
        note_line = (
            f'No SHG add-on days to remove'
            + (f' (imported baseline {baseline} kept)' if baseline else '')
            + '.'
        )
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
        'add_on_days': baseline,
        'days_removed': removable,
        'imported_baseline': baseline,
    }, 'note_line': note_line}
