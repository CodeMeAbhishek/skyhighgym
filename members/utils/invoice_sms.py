"""Desk SMS for one invoice: payment copy + public invoice link."""

from __future__ import annotations

from django.db.models import Q
from django.utils import timezone

from members.utils.member_sms import (
    KIND_BALANCE,
    KIND_NEW,
    KIND_RENEW,
    KIND_UPGRADE,
    MemberSmsResult,
    send_member_sms,
)

INVOICE_SMS_KINDS = (KIND_NEW, KIND_RENEW, KIND_UPGRADE, KIND_BALANCE)
_UNSUPPORTED_TYPES = frozenset({'FREEZE', 'TRANSFER'})


def invoice_sms_kind_for_payment(payment) -> str | None:
    """Map an invoice payment to the sale SMS kind, or None when SMS is not offered."""
    if payment is None:
        return None
    if getattr(payment, 'refers_to_id', None):
        return None
    payment_type = (getattr(payment, 'payment_type', None) or '').strip().upper()
    if payment_type in _UNSUPPORTED_TYPES:
        return None
    if getattr(payment, 'clears_payment_id', None):
        return KIND_BALANCE
    if payment_type == 'UPGRADE':
        return KIND_UPGRADE

    from members.models import MemberNotifyLog, MemberSmsLog, PaymentHistory

    logged = (
        MemberSmsLog.objects.filter(
            member_id=payment.member_id,
            ref_key=str(payment.pk),
            kind__in=INVOICE_SMS_KINDS,
        )
        .order_by('sent_at')
        .first()
    )
    if logged is not None:
        return logged.kind

    notify = (
        MemberNotifyLog.objects.filter(
            payment_id=payment.pk,
            channel=MemberNotifyLog.CHANNEL_SMS,
            kind__in=INVOICE_SMS_KINDS,
        )
        .order_by('created_at')
        .first()
    )
    if notify is not None:
        return notify.kind

    if payment_type == 'RESALE':
        return KIND_RENEW

    earlier = (
        PaymentHistory.all_objects.filter(
            member_id=payment.member_id,
            refers_to__isnull=True,
            clears_payment__isnull=True,
            pk__lt=payment.pk,
        )
        .exclude(payment_type__in=_UNSUPPORTED_TYPES)
        .exists()
    )
    return KIND_RENEW if earlier else KIND_NEW


def invoice_sms_manual_ref(payment) -> str:
    stamp = timezone.now().strftime('%Y%m%d%H%M%S%f')
    return f'inv:m:{payment.pk}:{stamp}'[:64]


def latest_invoice_sms(member, payment):
    from members.models import MemberSmsLog

    pay_key = str(getattr(payment, 'pk', '') or '')
    if not pay_key:
        return None
    manual_prefix = f'inv:m:{pay_key}:'
    return (
        MemberSmsLog.objects.filter(
            member_id=member.pk,
            kind__in=INVOICE_SMS_KINDS,
        )
        .filter(Q(ref_key=pay_key) | Q(ref_key__startswith=manual_prefix))
        .order_by('-sent_at')
        .first()
    )


def send_invoice_payment_sms(member, payment, *, resend: bool = False) -> MemberSmsResult:
    kind = invoice_sms_kind_for_payment(payment)
    if not kind:
        return MemberSmsResult(ok=False, skipped=True, reason='unsupported')

    prior = latest_invoice_sms(member, payment)
    if prior is not None and not resend:
        return MemberSmsResult(ok=False, skipped=True, reason='already_sent')

    ref_key = str(payment.pk) if prior is None else invoice_sms_manual_ref(payment)
    return send_member_sms(
        member,
        kind,
        ref_key=ref_key,
        membership=getattr(payment, 'period', None),
        payment=payment,
    )
