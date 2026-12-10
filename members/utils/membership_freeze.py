"""Freeze lifecycle: schedule/activate/end + optional fee + optional device block."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from members.models import (
    DeviceCommandLog,
    MemberMembership,
    MembershipFreezeEvent,
    MembershipSettings,
    PaymentHistory,
)
from members.utils.device_access import queue_device_command
from members.utils.member_create import next_invoice_number


def _to_decimal(value) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0')


@transaction.atomic
def apply_freeze(
    membership: MemberMembership,
    *,
    reason: str,
    start_date,
    end_date,
    user=None,
    fee_amount=None,
    generate_invoice: bool = False,
    also_block_device: bool = False,
    payment_method: str = 'CASH',
) -> dict:
    """Create freeze (active or scheduled), optional fee payment, optional device block."""
    settings = MembershipSettings.load()
    fee = _to_decimal(fee_amount)
    if fee <= 0:
        fee = _to_decimal(settings.default_freeze_fee)
    if settings.require_freeze_fee and fee <= 0:
        raise ValueError('A freeze fee is required by Membership Settings.')

    membership.suspend(
        reason=reason,
        suspension_start_date=start_date,
        suspension_end_date=end_date,
        suspended_by=user,
    )

    today = timezone.localdate()
    status = (
        MembershipFreezeEvent.STATUS_ACTIVE
        if start_date <= today
        else MembershipFreezeEvent.STATUS_SCHEDULED
    )

    payment = None
    if fee > 0:
        from members.utils.client_notes import freeze_fee_comment

        payment = PaymentHistory(
            member=membership.member,
            period=membership,
            payment_date=today,
            invoice_date=today,
            amount=fee,
            rem_amount=Decimal('0'),
            payment_type='FREEZE',
            payment_method=payment_method or 'CASH',
            notes=freeze_fee_comment(start=start_date, end=end_date),
            generate_invoice=bool(generate_invoice),
            invoice_number=next_invoice_number() if generate_invoice else '',
            apply_taxes=False,
            created_by=user,
        )
        payment.full_clean()
        payment.save()
        try:
            from members.utils.invoice_lines import create_invoice_lines, line_spec_for_fee

            create_invoice_lines(
                payment,
                [line_spec_for_fee(payment=payment, label='Freeze charge')],
            )
        except Exception:
            pass

    blocked = False
    if also_block_device:
        queue_device_command(
            membership.member,
            action=DeviceCommandLog.ACTION_BLOCK,
            requested_by=user,
            detail='Blocked with membership freeze',
        )
        # Bug fix: ensure the software flag is set so unfreeze knows to reverse it
        membership.member.is_device_blocked = True
        membership.member.save(update_fields=['is_device_blocked'])
        blocked = True

    event = MembershipFreezeEvent.objects.create(
        membership=membership,
        member=membership.member,
        start_date=start_date,
        end_date=end_date,
        reason=reason or '',
        status=status,
        fee_amount=fee,
        payment=payment,
        also_blocked_device=blocked,
        created_by=user,
    )
    return {
        'event': event,
        'payment': payment,
        'scheduled': status == MembershipFreezeEvent.STATUS_SCHEDULED,
        'blocked_device': blocked,
    }


@transaction.atomic
def end_freeze(
    membership: MemberMembership,
    *,
    user=None,
    event: MembershipFreezeEvent | None = None,
) -> dict:
    """Unfreeze (or cancel scheduled) and close the open freeze event."""
    today = timezone.localdate()
    was_pending = bool(membership.freeze_pending and not membership.is_suspended)
    old_end = membership.end_date
    frozen_days = membership.unsuspend(unsuspended_by=user)

    open_event = event or (
        membership.freeze_events.filter(
            status__in=[
                MembershipFreezeEvent.STATUS_ACTIVE,
                MembershipFreezeEvent.STATUS_SCHEDULED,
            ]
        )
        .order_by('-created_at')
        .first()
    )
    if open_event:
        if was_pending:
            open_event.status = MembershipFreezeEvent.STATUS_CANCELLED
            open_event.days_applied = 0
        else:
            open_event.status = MembershipFreezeEvent.STATUS_ENDED
            open_event.days_applied = frozen_days
        open_event.ended_at = timezone.now()
        open_event.save(
            update_fields=['status', 'days_applied', 'ended_at']
        )

    # Auto-unblock device if it was blocked during this freeze
    unblocked_device = False
    if open_event and open_event.also_blocked_device and membership.member.is_device_blocked:
        from members.models import GymProfileSettings
        gym = GymProfileSettings.load()
        if gym.auto_unblock_on_unfreeze:
            queue_device_command(
                membership.member,
                action=DeviceCommandLog.ACTION_UNBLOCK,
                requested_by=user,
                detail='auto: freeze ended',
            )
            unblocked_device = True

    # End date may have been extended by frozen calendar days — move the expiry BLOCK.
    if membership.end_date and membership.end_date != old_end:
        try:
            from members.utils.scheduled_blocks import schedule_block_for_membership
            schedule_block_for_membership(membership)
        except Exception:
            pass

    return {
        'frozen_days': frozen_days,
        'old_end': old_end,
        'new_end': membership.end_date,
        'cancelled_scheduled': was_pending,
        'event': open_event,
        'unblocked_device': unblocked_device,
    }


def process_due_freezes(today=None) -> dict:
    """Activate scheduled freezes and auto-end freezes past planned end date."""
    today = today or timezone.localdate()
    activated = 0
    ended = 0

    pending = MemberMembership.all_objects.filter(
        freeze_pending=True,
        is_suspended=False,
        suspension_start_date__lte=today,
    ).select_related('member')
    for membership in pending:
        if membership.activate_pending_freeze():
            activated += 1
            ev = (
                membership.freeze_events.filter(
                    status=MembershipFreezeEvent.STATUS_SCHEDULED
                )
                .order_by('-created_at')
                .first()
            )
            if ev:
                ev.status = MembershipFreezeEvent.STATUS_ACTIVE
                ev.save(update_fields=['status'])

    due = MemberMembership.all_objects.filter(
        is_suspended=True,
        suspension_end_date__isnull=False,
        suspension_end_date__lte=today,
    ).select_related('member')
    for membership in due:
        end_freeze(membership, user=None)
        ended += 1

    return {'activated': activated, 'ended': ended, 'date': today.isoformat()}


def preview_unfreeze_extension(membership: MemberMembership, on_date=None) -> dict:
    """Days that would be added if unfrozen on on_date (early clawback preview)."""
    on_date = on_date or timezone.localdate()
    if not membership.is_suspended:
        return {'days': 0, 'new_end': membership.end_date, 'planned_remaining': 0}
    start = membership.suspension_start_date or on_date
    days = max(0, (on_date - start).days)
    new_end = membership.end_date
    if days and membership.end_date:
        new_end = membership.end_date + timedelta(days=days)
    planned_remaining = 0
    if membership.suspension_end_date and membership.suspension_end_date > on_date:
        planned_remaining = (membership.suspension_end_date - on_date).days
    return {
        'days': days,
        'new_end': new_end,
        'planned_remaining': planned_remaining,
    }
