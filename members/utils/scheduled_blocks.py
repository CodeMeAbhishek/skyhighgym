"""
Utilities for pre-scheduling device BLOCK commands at membership end time.

Call schedule_block_for_membership() whenever a membership is created or renewed.
Call cancel_scheduled_blocks() when a membership is renewed, transferred, or deleted
so we don't double-block a member who just paid.

The execute_pending_scheduled_blocks() function is called by:
  - block_expired_members management command (nightly + via webhook)
  - The Supabase pg_cron webhook (hourly)
  - Automatically on punch (via punch_ingest.py real-time hook)
"""

from __future__ import annotations

import datetime

import pytz
from django.utils import timezone

IST = pytz.timezone('Asia/Kolkata')
GYM_OPEN_HOUR_IST = 5  # 5:00 AM IST — block fires before gym opens


def _block_time_for(end_date: datetime.date) -> datetime.datetime:
    """Return the datetime to fire the block: end_date + 1 day at GYM_OPEN_HOUR_IST IST."""
    next_day = end_date + datetime.timedelta(days=1)
    naive = datetime.datetime(next_day.year, next_day.month, next_day.day, GYM_OPEN_HOUR_IST, 0, 0)
    return IST.localize(naive)


def schedule_block_for_membership(membership, *, cancel_existing: bool = True) -> None:
    """
    Create a ScheduledDeviceBlock for end_date + 1 day at 05:00 IST.
    Safe to call on every renewal — cancels the previous pending block first.
    """
    from members.models import GymProfileSettings, ScheduledDeviceBlock

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint or not gym.auto_block_on_expiry:
        return

    member = membership.member
    if not member.terminal_pin:
        return

    if not membership.end_date:
        return

    if cancel_existing:
        cancel_scheduled_blocks(member, reason='superseded by new membership')

    fire_at = _block_time_for(membership.end_date)

    # Don't schedule in the past — the nightly sweep will handle it
    if fire_at <= timezone.now():
        return

    ScheduledDeviceBlock.objects.create(
        member=member,
        membership=membership,
        scheduled_at=fire_at,
    )


def cancel_scheduled_blocks(member, *, reason: str = '') -> int:
    """Cancel all PENDING scheduled blocks for a member (call on renewal/transfer)."""
    from members.models import ScheduledDeviceBlock

    updated = ScheduledDeviceBlock.objects.filter(
        member=member,
        status=ScheduledDeviceBlock.STATUS_PENDING,
    ).update(status=ScheduledDeviceBlock.STATUS_CANCELLED)
    return updated


def execute_pending_scheduled_blocks(*, dry_run: bool = False) -> dict:
    """
    Fire all PENDING ScheduledDeviceBlock rows whose scheduled_at <= now().

    Called by the cron command and the webhook. Idempotent — already-blocked
    members and cancelled rows are skipped.
    """
    from members.models import DeviceCommandLog, GymProfileSettings, MemberMembership, ScheduledDeviceBlock
    from members.utils.device_access import queue_device_command

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint or not gym.auto_block_on_expiry:
        return {'skipped_config': True, 'executed': 0, 'skipped': 0}

    grace_days = gym.device_block_grace_days or 0
    now = timezone.now()

    due = ScheduledDeviceBlock.objects.filter(
        status=ScheduledDeviceBlock.STATUS_PENDING,
        scheduled_at__lte=now,
    ).select_related('member', 'membership')

    executed = 0
    skipped = 0

    for row in due:
        member = row.member

        # Skip if already blocked
        if member.is_device_blocked:
            row.status = ScheduledDeviceBlock.STATUS_DONE
            row.executed_at = now
            row.save(update_fields=['status', 'executed_at'])
            skipped += 1
            continue

        # Skip if no PIN
        if not member.terminal_pin:
            row.status = ScheduledDeviceBlock.STATUS_CANCELLED
            row.save(update_fields=['status'])
            skipped += 1
            continue

        # Skip if member now has an active membership (renewed after this was scheduled)
        latest = (
            MemberMembership.objects.filter(member=member)
            .order_by('-start_date', '-pk')
            .first()
        )
        if latest:
            latest.refresh_status(save=True)
        if latest and latest.status in (MemberMembership.STATUS_ACTIVE, MemberMembership.STATUS_FROZEN):
            row.status = ScheduledDeviceBlock.STATUS_CANCELLED
            row.save(update_fields=['status'])
            skipped += 1
            continue

        # Respect grace period
        if latest and latest.end_date:
            from datetime import timedelta
            cutoff = timezone.now().date() - timedelta(days=grace_days)
            if latest.end_date >= cutoff:
                skipped += 1
                continue

        if dry_run:
            executed += 1
            continue

        try:
            log = queue_device_command(
                member,
                action=DeviceCommandLog.ACTION_BLOCK,
                requested_by=None,
                detail='auto: scheduled block at membership expiry',
            )
            row.status = ScheduledDeviceBlock.STATUS_DONE
            row.executed_at = now
            row.linked_log = log
            row.save(update_fields=['status', 'executed_at', 'linked_log'])
            executed += 1
        except Exception:
            skipped += 1

    return {'executed': executed, 'skipped': skipped, 'dry_run': dry_run}
