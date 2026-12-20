"""
Utilities for pre-scheduling device BLOCK commands.

Membership expiry:
  schedule_block_for_membership() → end_date + 1 day at 05:00 IST
  cancel_scheduled_blocks() on renew/transfer (MEMBERSHIP_EXPIRY only)

Payment remaining due:
  schedule_block_for_payment_due() → rem_amount_due_date at 05:00 IST
  sync_payment_due_device_access() on payment create/edit/collect
  When rem_amount clears → cancel pending + UNBLOCK if membership still valid

execute_pending_scheduled_blocks() is called by:
  - block_expired_members management command
  - Supabase pg_cron webhook
  - punch_ingest real-time hook
"""

from __future__ import annotations

import datetime
from decimal import Decimal

import pytz
from django.utils import timezone

IST = pytz.timezone('Asia/Kolkata')
GYM_OPEN_HOUR_IST = 5  # 5:00 AM IST — block fires before gym opens


def _block_time_for(end_date: datetime.date) -> datetime.datetime:
    """Membership expiry: end_date + 1 day at GYM_OPEN_HOUR_IST IST."""
    next_day = end_date + datetime.timedelta(days=1)
    naive = datetime.datetime(next_day.year, next_day.month, next_day.day, GYM_OPEN_HOUR_IST, 0, 0)
    return IST.localize(naive)


def _due_block_time_for(due_date: datetime.date) -> datetime.datetime:
    """Payment due: block from the due date morning (gym open), not the day after."""
    naive = datetime.datetime(due_date.year, due_date.month, due_date.day, GYM_OPEN_HOUR_IST, 0, 0)
    return IST.localize(naive)


def schedule_block_for_membership(membership, *, cancel_existing: bool = True):
    """
    Create a ScheduledDeviceBlock for end_date + 1 day at 05:00 IST.
    Safe to call on every renewal — cancels the previous pending membership blocks first.
    """
    from members.models import GymProfileSettings, ScheduledDeviceBlock

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint or not gym.auto_block_on_expiry:
        return None

    member = membership.member
    if not member.terminal_pin:
        return None

    from members.utils.combined_programme import covering_membership

    covering = covering_membership(member) or membership
    if covering.end_date and (
        not membership.end_date or covering.end_date >= membership.end_date
    ):
        membership = covering

    if not membership.end_date:
        return None

    if cancel_existing:
        cancel_scheduled_blocks(member, reason='superseded by new membership')

    fire_at = _block_time_for(membership.end_date)

    # Don't schedule in the past — the nightly sweep will handle it
    if fire_at <= timezone.now():
        return None

    return ScheduledDeviceBlock.objects.create(
        member=member,
        membership=membership,
        kind=ScheduledDeviceBlock.KIND_MEMBERSHIP_EXPIRY,
        scheduled_at=fire_at,
    )


def cancel_scheduled_blocks(member, *, reason: str = '') -> int:
    """Cancel PENDING membership-expiry blocks (call on renewal/transfer)."""
    from members.models import ScheduledDeviceBlock

    return ScheduledDeviceBlock.objects.filter(
        member=member,
        kind=ScheduledDeviceBlock.KIND_MEMBERSHIP_EXPIRY,
        status=ScheduledDeviceBlock.STATUS_PENDING,
    ).update(status=ScheduledDeviceBlock.STATUS_CANCELLED)


def cancel_scheduled_payment_due_blocks(payment, *, reason: str = '') -> int:
    """Cancel PENDING payment-due blocks for one payment row."""
    from members.models import ScheduledDeviceBlock

    return ScheduledDeviceBlock.objects.filter(
        payment=payment,
        kind=ScheduledDeviceBlock.KIND_PAYMENT_DUE,
        status=ScheduledDeviceBlock.STATUS_PENDING,
    ).update(status=ScheduledDeviceBlock.STATUS_CANCELLED)


def member_has_overdue_payment_due(member, *, as_of: datetime.date | None = None) -> bool:
    """True when any non-refund payment still has rem_amount past its due date."""
    from members.models import PaymentHistory

    as_of = as_of or timezone.localdate()
    return PaymentHistory.all_objects.filter(
        member=member,
        rem_amount__gt=0,
        rem_amount_due_date__isnull=False,
        rem_amount_due_date__lte=as_of,
        refers_to__isnull=True,
    ).exists()


# Back-compat alias used internally
_member_has_overdue_remaining = member_has_overdue_payment_due


def _member_has_active_membership(member) -> bool:
    from members.utils.combined_programme import member_has_active_programme

    return member_has_active_programme(member)


def maybe_unblock_after_dues_cleared(member, *, requested_by=None, detail: str = '') -> object | None:
    """
    If the member was blocked for unpaid dues and no overdue rem remains,
    restore access (UNBLOCK) when membership is still active/frozen.
    """
    from members.models import DeviceCommandLog
    from members.utils.device_access import queue_device_command

    if not member.is_device_blocked:
        return None
    if _member_has_overdue_remaining(member):
        return None
    if not _member_has_active_membership(member):
        return None

    return queue_device_command(
        member,
        action=DeviceCommandLog.ACTION_UNBLOCK,
        requested_by=requested_by,
        detail=detail or 'auto: remaining amount cleared — restore access',
    )


def _execute_payment_due_row(row, *, now, dry_run: bool = False):
    """Fire or cancel one PAYMENT_DUE ScheduledDeviceBlock that is due."""
    from members.models import DeviceCommandLog, PaymentHistory, ScheduledDeviceBlock
    from members.utils.device_access import queue_device_command

    member = row.member
    payment = row.payment

    rem = Decimal('0')
    due = None
    if payment is not None:
        try:
            payment.refresh_from_db()
            rem = payment.rem_amount or Decimal('0')
            due = payment.rem_amount_due_date
        except PaymentHistory.DoesNotExist:
            payment = None

    if payment is None or rem <= 0 or due is None:
        row.status = ScheduledDeviceBlock.STATUS_CANCELLED
        row.save(update_fields=['status'])
        return 'cancelled'

    if member.is_device_blocked:
        row.status = ScheduledDeviceBlock.STATUS_DONE
        row.executed_at = now
        row.save(update_fields=['status', 'executed_at'])
        return 'skipped_already_blocked'

    if not member.terminal_pin:
        row.status = ScheduledDeviceBlock.STATUS_CANCELLED
        row.save(update_fields=['status'])
        return 'cancelled'

    if dry_run:
        return 'executed'

    log = queue_device_command(
        member,
        action=DeviceCommandLog.ACTION_BLOCK,
        requested_by=None,
        detail=f'auto: payment remaining due (payment #{payment.pk}, due {due.isoformat()})',
    )
    row.status = ScheduledDeviceBlock.STATUS_DONE
    row.executed_at = now
    row.linked_log = log
    row.save(update_fields=['status', 'executed_at', 'linked_log'])
    return 'executed'


def schedule_block_for_payment_due(payment, *, execute_if_due: bool = True):
    """
    Schedule (or immediately fire) a BLOCK when rem_amount > 0 and a due date is set.
    Replaces any prior PENDING PAYMENT_DUE row for the same payment.
    """
    from members.models import GymProfileSettings, ScheduledDeviceBlock

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint:
        return None

    rem = payment.rem_amount or Decimal('0')
    due = payment.rem_amount_due_date
    member = payment.member

    cancel_scheduled_payment_due_blocks(payment, reason='reschedule')

    if rem <= 0 or due is None:
        return None
    if not member.terminal_pin:
        return None

    fire_at = _due_block_time_for(due)
    row = ScheduledDeviceBlock.objects.create(
        member=member,
        payment=payment,
        membership=getattr(payment, 'period', None),
        kind=ScheduledDeviceBlock.KIND_PAYMENT_DUE,
        scheduled_at=fire_at,
    )

    if execute_if_due and fire_at <= timezone.now():
        result = _execute_payment_due_row(row, now=timezone.now(), dry_run=False)
        if result == 'executed':
            row.refresh_from_db()
        elif result == 'cancelled':
            row.refresh_from_db()

    return row


def sync_payment_due_device_access(payment, *, requested_by=None) -> None:
    """
    Keep biometric access in sync with a payment's remaining balance.

    - rem > 0 + due date → schedule/fire payment-due BLOCK
    - rem cleared → cancel pending payment-due rows; UNBLOCK if safe
    """
    rem = payment.rem_amount or Decimal('0')
    if rem > 0 and payment.rem_amount_due_date:
        schedule_block_for_payment_due(payment)
        return

    cancel_scheduled_payment_due_blocks(payment, reason='remaining amount cleared')
    maybe_unblock_after_dues_cleared(
        payment.member,
        requested_by=requested_by,
        detail=f'auto: remaining cleared on payment #{payment.pk}',
    )


def execute_pending_scheduled_blocks(*, dry_run: bool = False) -> dict:
    """
    Fire all PENDING ScheduledDeviceBlock rows whose scheduled_at <= now().

    Membership-expiry rows skip members who renewed / are still active.
    Payment-due rows block even when membership is active (unpaid balance).
    """
    from members.models import DeviceCommandLog, GymProfileSettings, MemberMembership, ScheduledDeviceBlock
    from members.utils.device_access import queue_device_command

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint:
        return {'skipped_config': True, 'executed': 0, 'skipped': 0}

    grace_days = gym.device_block_grace_days or 0
    now = timezone.now()

    due = ScheduledDeviceBlock.objects.filter(
        status=ScheduledDeviceBlock.STATUS_PENDING,
        scheduled_at__lte=now,
    ).select_related('member', 'membership', 'payment')

    executed = 0
    skipped = 0
    payment_due_executed = 0
    payment_due_skipped = 0

    for row in due:
        if row.kind == ScheduledDeviceBlock.KIND_PAYMENT_DUE:
            try:
                result = _execute_payment_due_row(row, now=now, dry_run=dry_run)
            except Exception:
                payment_due_skipped += 1
                skipped += 1
                continue
            if result == 'executed':
                payment_due_executed += 1
                executed += 1
            else:
                payment_due_skipped += 1
                skipped += 1
            continue

        # --- membership expiry path (requires auto_block_on_expiry) ---
        if not gym.auto_block_on_expiry:
            skipped += 1
            continue

        member = row.member

        if member.is_device_blocked:
            row.status = ScheduledDeviceBlock.STATUS_DONE
            row.executed_at = now
            row.save(update_fields=['status', 'executed_at'])
            skipped += 1
            continue

        if not member.terminal_pin:
            row.status = ScheduledDeviceBlock.STATUS_CANCELLED
            row.save(update_fields=['status'])
            skipped += 1
            continue

        from members.utils.combined_programme import (
            covering_membership,
            latest_programme_end_date,
            member_has_active_programme,
        )

        if member_has_active_programme(member):
            row.status = ScheduledDeviceBlock.STATUS_CANCELLED
            row.save(update_fields=['status'])
            covering = covering_membership(member)
            if covering is not None:
                try:
                    schedule_block_for_membership(covering)
                except Exception:
                    pass
            skipped += 1
            continue

        latest_end = latest_programme_end_date(member)
        if latest_end:
            from datetime import timedelta
            cutoff = timezone.now().date() - timedelta(days=grace_days)
            if latest_end >= cutoff:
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

    return {
        'executed': executed,
        'skipped': skipped,
        'payment_due_executed': payment_due_executed,
        'payment_due_skipped': payment_due_skipped,
        'dry_run': dry_run,
    }
