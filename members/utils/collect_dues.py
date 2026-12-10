"""Collect outstanding rem_amount with a full payment capture (method / splits)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone


def pending_dues_qs(member, *, payment_id: int | None = None):
    from members.models import PaymentHistory

    qs = (
        PaymentHistory.all_objects.filter(
            member=member,
            rem_amount__gt=0,
            refers_to__isnull=True,
        )
        .select_related('period', 'period__package')
        .order_by('payment_date', 'pk')
    )
    if payment_id:
        qs = qs.filter(pk=payment_id)
    return qs


def dues_summary(pending) -> dict[str, Any]:
    lines = []
    total = Decimal('0')
    for p in pending:
        rem = p.rem_amount or Decimal('0')
        if rem <= 0:
            continue
        total += rem
        inv = (p.invoice_number or '').strip() or f'#{p.pk}'
        pkg = ''
        if p.period_id and getattr(p.period, 'package_id', None) and p.period.package_id:
            pkg = p.period.package.name
        lines.append({
            'payment': p,
            'invoice': inv,
            'rem': rem,
            'due_date': p.rem_amount_due_date,
            'period': p.period,
            'package_name': pkg,
            'payment_type': p.payment_type,
        })
    return {'lines': lines, 'total': total}


def apply_dues_collection(
    *,
    member,
    pending: list,
    amount: Decimal,
    payment_date,
    payment_method: str,
    extras: dict[str, str],
    notes: str,
    created_by,
    request=None,
    splits: list | None = None,
    generate_invoice: bool = False,
) -> dict[str, Any]:
    """
    Create balance PaymentHistory rows (same membership period + type as each
    original), reduce rem_amount FIFO, sync biometric payment-due blocks.
    """
    from members.models import PaymentHistory
    from members.utils.payment_splits import save_splits
    from members.utils.scheduled_blocks import sync_payment_due_device_access

    amount = Decimal(str(amount or 0))
    if amount <= 0:
        raise ValueError('Enter the amount collected.')

    lines = [p for p in pending if (p.rem_amount or 0) > 0]
    total_due = sum((p.rem_amount or Decimal('0')) for p in lines)
    if amount > total_due:
        raise ValueError(f'Amount cannot exceed outstanding ₹{total_due}.')

    if splits and len(lines) > 1:
        raise ValueError('Split payment is only available when collecting against one invoice.')

    left = amount
    created: list[PaymentHistory] = []
    cleared: list[PaymentHistory] = []

    with transaction.atomic():
        for original in lines:
            if left <= 0:
                break
            rem = original.rem_amount or Decimal('0')
            if rem <= 0:
                continue
            take = rem if left >= rem else left
            inv = (original.invoice_number or '').strip() or f'#{original.pk}'
            from members.utils.client_notes import balance_payment_comment

            auto_note = balance_payment_comment(
                amount=take,
                invoice=inv,
                sale_date=original.payment_date,
            )
            staff_note = (notes or '').strip()
            receipt_notes = (
                f'{auto_note}\n{staff_note}' if staff_note else auto_note
            )
            balance_payment = PaymentHistory(
                member=member,
                period=original.period,
                payment_date=payment_date or timezone.localdate(),
                invoice_date=payment_date or timezone.localdate(),
                amount=take,
                rem_amount=Decimal('0'),
                rem_amount_due_date=None,
                payment_type=original.payment_type,
                payment_method=payment_method or 'CASH',
                transaction_id=extras.get('transaction_id', ''),
                bank_name=extras.get('bank_name', ''),
                cheque_number=extras.get('cheque_number', ''),
                approve_code=extras.get('approve_code', ''),
                card_type=extras.get('card_type', ''),
                upi_or_ref=extras.get('upi_or_ref', ''),
                notes=receipt_notes,
                generate_invoice=bool(generate_invoice),
                clears_payment=original,
                created_by=created_by,
            )
            balance_payment.full_clean()
            balance_payment.save()

            if splits and len(created) == 0:
                # Attach splits only to the (sole) balance receipt when one invoice.
                save_splits(balance_payment, splits)

            original.rem_amount = rem - take
            if original.rem_amount <= 0:
                original.rem_amount = Decimal('0')
                original.rem_amount_due_date = None
                original.save(update_fields=['rem_amount', 'rem_amount_due_date'])
            else:
                original.save(update_fields=['rem_amount'])

            sync_payment_due_device_access(original, requested_by=created_by)
            created.append(balance_payment)
            cleared.append(original)
            left -= take

    return {
        'created': created,
        'cleared': cleared,
        'total_collected': amount - left,
    }
