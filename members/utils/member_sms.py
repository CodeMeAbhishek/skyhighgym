"""
Owner-approved member TextBee SMS (GymOWl copy) + SMS_LIVE / test-phone safety.

Templates: Notion “Sky High Gym — Member SMS plan”.
Add-on days SMS is intentionally not implemented.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.db import IntegrityError

from members.utils.textbee import normalize_e164, send_sms, textbee_configured

logger = logging.getLogger(__name__)

KIND_NEW = 'new'
KIND_RENEW = 'renew'
KIND_UPGRADE = 'upgrade'
KIND_BALANCE = 'balance'
KIND_THANK_YOU = 'thank_you'
KIND_DUE = 'due'
KIND_BIRTHDAY = 'birthday'
KIND_FOLLOWUP = 'followup'

_PAYMENT_SMS_KINDS = frozenset({KIND_NEW, KIND_RENEW, KIND_UPGRADE, KIND_BALANCE})

_TEMPLATES = {
    KIND_NEW: (
        'Dear {NAME}, this is to confirm that we have received a payment of Rs. {AMOUNT} '
        'Plan Name: {PLAN}, Duration: {DURATION}, Start Date: {START}, End Date: {END} '
        'Regards Skyhigh Gym and Fitness.\n'
        'Invoice: {INVOICE_URL}'
    ),
    KIND_RENEW: (
        'Dear {NAME}, this is to confirm that we have received a payment of Rs. {AMOUNT}(Renew) '
        'Plan Name: {PLAN}, Duration: {DURATION}, Start Date: {START}, End Date: {END} '
        'Regards Skyhigh Gym and Fitness.\n'
        'Invoice: {INVOICE_URL}'
    ),
    KIND_UPGRADE: (
        'Dear {NAME}, Your payment of Rs. {AMOUNT} received for upgrade membership plan. '
        'Plan Name: {PLAN}, Duration: {DURATION}, Start Date: {START}, End Date: {END}. '
        'Regards Skyhigh Gym and Fitness.\n'
        'Invoice: {INVOICE_URL}'
    ),
    KIND_BALANCE: (
        'Dear {NAME}, this is to confirm that we have received your balance payment of '
        'Rs. {AMOUNT}. Plan Name: {PLAN}, Duration: {DURATION}. '
        'Regards Skyhigh Gym and Fitness.\n'
        'Invoice: {INVOICE_URL}'
    ),
    KIND_THANK_YOU: (
        'Dear {NAME}, Thank you for visiting Skyhigh Gym and Fitness. '
        'For more information call on {GYM_PHONE}'
    ),
    KIND_DUE: (
        'Dear {NAME}, Your {PLAN} for {DURATION} will be due on {DUE_DATE}. '
        'Connect with gym front desk for renewal. Ignore if done.'
    ),
    KIND_BIRTHDAY: (
        'Dear {NAME}, Happy Birthday from Sky High Gym and Fitness! '
        'Wishing you a strong year ahead.'
    ),
    KIND_FOLLOWUP: (
        'Dear {NAME}, we missed you at Skyhigh Gym and Fitness. '
        'It has been {DAYS} days since your last visit. '
        'Come back this week and keep going. Call the front desk if you need help.'
    ),
}

_FOLLOWUP_NEVER_TEMPLATE = (
    'Dear {NAME}, we have not seen you yet at Skyhigh Gym and Fitness. '
    'Your membership is active. Come train with us this week. '
    'Call the front desk if you need help.'
)


@dataclass
class MemberSmsResult:
    ok: bool
    skipped: bool = False
    reason: str = ''
    batch_id: str = ''
    message: str = ''


def _digits(phone: str) -> str:
    return re.sub(r'\D', '', phone or '')


def _phone_key(phone: str) -> str:
    """Normalize for allowlist compare: last 10 digits when Indian mobile."""
    d = _digits(phone)
    if len(d) >= 10:
        return d[-10:]
    return d


def sms_test_phone_keys() -> set[str]:
    raw = (getattr(settings, 'SMS_TEST_PHONES', '') or '').strip()
    keys: set[str] = set()
    for part in raw.replace(';', ',').split(','):
        part = part.strip()
        if not part:
            continue
        k = _phone_key(part)
        if k:
            keys.add(k)
    return keys


def sms_live_enabled() -> bool:
    return bool(getattr(settings, 'SMS_LIVE', False))


def phone_allowed_for_sms(phone: str) -> bool:
    """
    When SMS_LIVE is False, only SMS_TEST_PHONES may receive TextBee SMS.
    Empty allowlist + not live ⇒ nobody.
    """
    if sms_live_enabled():
        return bool(_phone_key(phone))
    allowed = sms_test_phone_keys()
    if not allowed:
        return False
    return _phone_key(phone) in allowed


def _fmt_date(value) -> str:
    if value is None:
        return ''
    if hasattr(value, 'strftime'):
        return value.strftime('%d-%m-%Y')
    return str(value)


def _fmt_amount(value) -> str:
    if value is None:
        return '0'
    try:
        from decimal import Decimal
        d = Decimal(str(value))
        if d == d.to_integral_value():
            return str(int(d))
        return f'{d:.2f}'
    except Exception:
        return str(value)


def plan_duration_labels(membership) -> tuple[str, str]:
    if not membership:
        return '', ''
    package = getattr(membership, 'package', None)
    if package is not None:
        plan = (package.name or '').strip()
        try:
            duration = package.get_duration_display_label()
        except Exception:
            duration = (getattr(membership, 'plan', None) or '').strip()
        return plan, duration
    plan = (getattr(membership, 'plan', None) or '').strip()
    return plan, plan


def gym_phone_display() -> str:
    try:
        from members.models import GymProfileSettings
        contact = (GymProfileSettings.load().contact or '').strip()
        if contact:
            return contact
    except Exception:
        pass
    return (getattr(settings, 'GYM_CONTACT', '') or '').strip()


def render_member_sms(kind: str, context: dict[str, Any]) -> str:
    """Canonical member message body (SMS and member email use the same text)."""
    template = _TEMPLATES.get(kind)
    if kind == KIND_FOLLOWUP and context.get('NEVER'):
        template = _FOLLOWUP_NEVER_TEMPLATE
    if not template:
        return ''
    invoice_url = str(context.get('INVOICE_URL') or '').strip()
    safe = {
        'NAME': str(context.get('NAME') or ''),
        'AMOUNT': str(context.get('AMOUNT') or ''),
        'PLAN': str(context.get('PLAN') or ''),
        'DURATION': str(context.get('DURATION') or ''),
        'START': str(context.get('START') or ''),
        'END': str(context.get('END') or ''),
        'GYM_PHONE': str(context.get('GYM_PHONE') or gym_phone_display()),
        'DUE_DATE': str(context.get('DUE_DATE') or ''),
        'DAYS': str(context.get('DAYS') or ''),
        'INVOICE_URL': invoice_url,
    }
    try:
        body = template.format(**safe)
    except Exception:
        logger.exception('SMS template render failed for kind=%s', kind)
        return ''
    # Soft-fail: drop trailing Invoice line when share URL was not issued
    if kind in _PAYMENT_SMS_KINDS and not invoice_url:
        body = re.sub(r'\nInvoice:\s*$', '', body).rstrip()
    return body


def member_email_subject(kind: str, context: dict[str, Any] | None = None) -> str:
    """Legacy short subject helper. Prefer ``member_email.send_member_notify_email`` for member mail."""
    ctx = context or {}
    plan = str(ctx.get('PLAN') or 'Membership')
    subjects = {
        KIND_NEW: f'Payment confirmation — {plan}',
        KIND_RENEW: f'Renewal payment confirmation — {plan}',
        KIND_UPGRADE: f'Upgrade payment confirmation — {plan}',
        KIND_BALANCE: f'Balance payment confirmation — {plan}',
        KIND_THANK_YOU: 'Thank you for visiting Skyhigh Gym and Fitness',
        KIND_DUE: f'Membership due reminder — {plan}',
        KIND_BIRTHDAY: 'Happy Birthday from Sky High Gym and Fitness',
        KIND_FOLLOWUP: 'Attendance follow-up reminder',
    }
    return subjects.get(kind, 'Skyhigh Gym and Fitness')


def context_from_sale(member, membership=None, payment=None, *, kind: str = '') -> dict[str, Any]:
    plan, duration = plan_duration_labels(membership)
    amount = getattr(payment, 'amount', None) if payment is not None else None
    start = getattr(membership, 'start_date', None) if membership is not None else None
    end = getattr(membership, 'end_date', None) if membership is not None else None
    ctx = {
        'NAME': (getattr(member, 'name', None) or '').strip() or 'Member',
        'AMOUNT': _fmt_amount(amount),
        'PLAN': plan or 'Membership',
        'DURATION': duration or '',
        'START': _fmt_date(start),
        'END': _fmt_date(end),
        'GYM_PHONE': gym_phone_display(),
        'DUE_DATE': _fmt_date(end),
        'INVOICE_URL': '',
    }
    if payment is not None and kind in _PAYMENT_SMS_KINDS:
        try:
            from members.utils.invoice_share import issue_invoice_share_url

            ctx['INVOICE_URL'] = issue_invoice_share_url(payment)
        except Exception:
            logger.exception(
                'Invoice share URL issue failed payment=%s',
                getattr(payment, 'pk', None),
            )
            ctx['INVOICE_URL'] = ''
    return ctx


def message_body_for_sms_log(log, *, persist: bool = False) -> str:
    """Return stored SMS body, or reconstruct from payment/membership for older logs."""
    stored = (getattr(log, 'message', None) or '').strip()
    if stored:
        return stored

    from members.models import MemberMembership, PaymentHistory

    payment = None
    membership = None
    ref = (getattr(log, 'ref_key', None) or '').strip()
    kind = (getattr(log, 'kind', None) or '').strip()

    if ref.isdigit():
        payment = (
            PaymentHistory.all_objects.filter(pk=int(ref))
            .select_related('period', 'member')
            .first()
        )
        if payment is not None:
            membership = payment.period
    elif ref.startswith('thank_you:'):
        pay_part = ref.split(':', 1)[1].strip()
        if pay_part.isdigit():
            payment = (
                PaymentHistory.all_objects.filter(pk=int(pay_part))
                .select_related('period', 'member')
                .first()
            )
            if payment is not None:
                membership = payment.period
    elif ref.startswith('due:'):
        parts = ref.split(':')
        if len(parts) >= 2 and parts[1].isdigit():
            membership = (
                MemberMembership.all_objects.filter(pk=int(parts[1]))
                .select_related('member', 'package')
                .first()
            )

    member = getattr(log, 'member', None)
    if member is None:
        return ''

    # Reconstruct without issuing new share tokens (kind empty → no URL side-effect)
    ctx = context_from_sale(member, membership=membership, payment=payment, kind='')
    if kind == KIND_DUE and membership is not None and membership.end_date:
        ctx['DUE_DATE'] = _fmt_date(membership.end_date)
    body = render_member_sms(kind, ctx)
    if persist and body and getattr(log, 'pk', None):
        try:
            type(log).objects.filter(pk=log.pk).update(message=body)
            log.message = body
        except Exception:
            logger.exception('Failed to persist reconstructed SMS body for log=%s', log.pk)
    return body


def intended_sms_body(member, kind: str, ref_key: str = '') -> str:
    """Exact SMS text from the same SSOT as SMS Report (`message_body_for_sms_log`)."""
    from members.models import MemberSmsLog

    key = (ref_key or '').strip()
    log = None
    if member is not None and getattr(member, 'pk', None) and key:
        log = (
            MemberSmsLog.objects.filter(member_id=member.pk, kind=kind, ref_key=key)
            .select_related('member')
            .first()
        )
    if log is None:
        log = MemberSmsLog(
            member=member,
            kind=kind,
            ref_key=key,
            message='',
        )
    return message_body_for_sms_log(log, persist=False)


def send_member_sms(
    member,
    kind: str,
    *,
    context: dict[str, Any] | None = None,
    ref_key: str = '',
    membership=None,
    payment=None,
    ignore_allow_sms: bool = False,
) -> MemberSmsResult:
    """
    Gate (SSOT): notify_gates.member_sms_allowed_for_kind + TextBee + SMS_LIVE/allowlist.
    ignore_allow_sms is only for the automatic attendance follow-up job.
    Soft-fail: never raises into sale UX.
    Every outcome is written to the owner event log.
    """
    key = (ref_key or '').strip() or f'{kind}:{getattr(member, "pk", "")}'
    result = _send_member_sms_attempt(
        member,
        kind,
        context=context,
        ref_key=key,
        membership=membership,
        payment=payment,
        ignore_allow_sms=ignore_allow_sms,
    )
    try:
        from members.utils.owner_notifications import record_sms_outcome

        record_sms_outcome(member, kind, result, ref_key=key)
    except Exception:
        logger.exception('Failed to record owner SMS log member=%s kind=%s', getattr(member, 'pk', None), kind)
    return result


def _send_member_sms_attempt(
    member,
    kind: str,
    *,
    context: dict[str, Any] | None = None,
    ref_key: str = '',
    membership=None,
    payment=None,
    ignore_allow_sms: bool = False,
) -> MemberSmsResult:
    from members.models import MemberSmsLog
    from members.utils.notify_gates import member_sms_allowed_for_kind

    try:
        key = (ref_key or '').strip() or f'{kind}:{getattr(member, "pk", "")}'
        preview = intended_sms_body(member, kind, key)

        if not ignore_allow_sms and not member_sms_allowed_for_kind(kind):
            return MemberSmsResult(ok=False, skipped=True, reason='sms_gate_off', message=preview)

        if not textbee_configured():
            return MemberSmsResult(
                ok=False, skipped=True, reason='textbee_unconfigured', message=preview
            )

        phone = (getattr(member, 'phone', None) or '').strip()
        if not phone:
            return MemberSmsResult(ok=False, skipped=True, reason='no_phone', message=preview)

        if not phone_allowed_for_sms(phone):
            return MemberSmsResult(
                ok=False, skipped=True, reason='not_on_allowlist', message=preview
            )

        if context is not None:
            ctx = dict(context)
            # Ensure payment SMS get a share URL unless caller already set one
            if (
                kind in _PAYMENT_SMS_KINDS
                and payment is not None
                and not str(ctx.get('INVOICE_URL') or '').strip()
            ):
                try:
                    from members.utils.invoice_share import issue_invoice_share_url

                    ctx['INVOICE_URL'] = issue_invoice_share_url(payment)
                except Exception:
                    logger.exception(
                        'Invoice share URL issue failed payment=%s',
                        getattr(payment, 'pk', None),
                    )
                    ctx['INVOICE_URL'] = ''
        else:
            ctx = context_from_sale(
                member, membership=membership, payment=payment, kind=kind
            )
        body = render_member_sms(kind, ctx)
        if not body:
            return MemberSmsResult(ok=False, skipped=True, reason='empty_body', message=preview)

        if MemberSmsLog.objects.filter(member_id=member.pk, kind=kind, ref_key=key).exists():
            stored = intended_sms_body(member, kind, key) or body
            return MemberSmsResult(
                ok=False, skipped=True, reason='already_sent', message=stored
            )

        result = send_sms(phone, body)
        if not result.ok:
            logger.warning(
                'Member SMS failed member=%s kind=%s: %s',
                getattr(member, 'pk', None),
                kind,
                result.message,
            )
            return MemberSmsResult(
                ok=False,
                skipped=False,
                reason=result.message or 'send_failed',
                message=body,
            )

        try:
            MemberSmsLog.objects.create(
                member=member,
                kind=kind,
                ref_key=key,
                phone=normalize_e164(phone) or phone,
                message=body,
                batch_id=result.batch_id or '',
            )
        except IntegrityError:
            stored = intended_sms_body(member, kind, key) or body
            return MemberSmsResult(
                ok=False, skipped=True, reason='already_sent', message=stored
            )

        return MemberSmsResult(ok=True, batch_id=result.batch_id or '', message=body)
    except Exception as exc:
        logger.exception('Member SMS unexpected error kind=%s: %s', kind, exc)
        return MemberSmsResult(ok=False, skipped=False, reason=str(exc)[:200])


def owner_sms_phones() -> list[str]:
    """Owner/desk phones for Allow Owner SMS (Employee phone of gym owners + gym contact)."""
    phones: list[str] = []
    seen: set[str] = set()

    def _add(raw: str):
        n = normalize_e164(raw)
        if not n:
            return
        key = _phone_key(n)
        if not key or key in seen:
            return
        if not phone_allowed_for_sms(n):
            return
        seen.add(key)
        phones.append(n)

    try:
        from members.models import Employee, GymProfileSettings
        from members.utils.owner_export import is_gym_owner_exporter

        contact = (GymProfileSettings.load().contact or '').strip()
        _add(contact)

        for emp in Employee.objects.filter(is_active=True).exclude(phone='').select_related('user'):
            user = getattr(emp, 'user', None)
            if user is not None and is_gym_owner_exporter(user):
                _add(emp.phone)
    except Exception:
        logger.exception('owner_sms_phones failed')

    return phones


def send_owner_sms(message: str) -> MemberSmsResult:
    """Deprecated path — owner alerts are email-only (notify_gates.owner_email_allowed)."""
    return MemberSmsResult(ok=False, skipped=True, reason='owner_sms_disabled')
