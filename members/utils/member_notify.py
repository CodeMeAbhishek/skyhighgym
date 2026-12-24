"""
Auto member/owner notifications after sales and daily due/birthday jobs.

All channel/event decisions go through ``members.utils.notify_gates`` (SSOT).
Member SMS = short GymOWl copy; member email = professional HTML (+ invoice PDF on sales).
Sale notify runs in a background thread after DB commit so desk UX stays fast.
Never raises into sale UX.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
from typing import Any

from django.db import close_old_connections, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def _safe(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        logger.exception('member_notify soft-fail in %s', getattr(fn, '__name__', fn))
        return exc


def _member_email(member) -> str:
    email = (getattr(member, 'email', None) or '').strip()
    if email and '@' in email:
        return email
    return ''


def _running_tests() -> bool:
    if os.environ.get('DJANGO_TEST', '').strip().lower() in ('1', 'true', 'yes', 'on'):
        return True
    return any(arg in ('test', 'pytest') for arg in sys.argv)


def _record_notify(
    *,
    member=None,
    channel: str,
    kind: str,
    status: str,
    ref_key: str = '',
    recipient: str = '',
    detail: str = '',
    payment_id=None,
    membership_id=None,
    subject: str = '',
):
    try:
        from members.models import MemberNotifyLog

        MemberNotifyLog.objects.create(
            member=member,
            channel=channel,
            kind=kind,
            status=status,
            ref_key=(ref_key or '')[:64],
            recipient=(recipient or '')[:254],
            subject=(subject or '')[:200],
            detail=(detail or '')[:4000],
            payment_id=payment_id,
            membership_id=membership_id,
        )
    except Exception:
        logger.exception('Failed to write MemberNotifyLog')


def _exc_detail(exc: BaseException) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    return text[:4000]


def _member_email_subject(kind: str, ctx=None, *, invoice_attached: bool = False) -> str:
    from members.utils.member_email import build_member_notify_context

    try:
        return (
            build_member_notify_context(
                kind, ctx or {}, invoice_attached=invoice_attached
            ).get('subject_title')
            or ''
        )[:200]
    except Exception:
        return ''


def _send_owner_email(subject: str, body: str) -> bool:
    """Record owner sale alerts on Email Report. Gym Gmail is not mailed."""
    return True


def notify_after_sale(
    member,
    *,
    kind: str,
    membership=None,
    payment=None,
) -> dict[str, Any]:
    """
    kind: 'new' | 'renew' | 'upgrade' | 'balance' (collect dues)
    Member SMS/email + owner email; gates via notify_gates SSOT.
    """
    from members.utils.member_email import send_member_notify_email
    from members.utils.member_sms import (
        KIND_BALANCE,
        KIND_NEW,
        KIND_RENEW,
        KIND_THANK_YOU,
        KIND_UPGRADE,
        context_from_sale,
        send_member_sms,
    )
    from members.utils.notify_gates import member_email_allowed, owner_email_allowed

    out: dict[str, Any] = {
        'sms': None,
        'thank_you': None,
        'email': False,
        'thank_you_email': False,
        'owner_email': False,
    }
    kind_map = {
        'new': KIND_NEW,
        'renew': KIND_RENEW,
        'upgrade': KIND_UPGRADE,
        'balance': KIND_BALANCE,
    }
    sms_kind = kind_map.get(kind)
    if not sms_kind:
        return out

    event = 'new_member' if kind == 'new' else 'payment'
    ctx = context_from_sale(member, membership=membership, payment=payment)
    pay_key = str(getattr(payment, 'pk', '') or f'{member.pk}:{sms_kind}:{timezone.now().date()}')
    payment_id = getattr(payment, 'pk', None)
    membership_id = getattr(membership, 'pk', None)

    sms_res = _safe(
        send_member_sms,
        member,
        sms_kind,
        context=ctx,
        ref_key=pay_key,
        membership=membership,
        payment=payment,
    )
    out['sms'] = sms_res if not isinstance(sms_res, BaseException) else None
    if isinstance(sms_res, BaseException):
        _record_notify(
            member=member,
            channel='sms',
            kind=sms_kind,
            status='failed',
            ref_key=pay_key,
            recipient=getattr(member, 'phone', '') or '',
            detail=_exc_detail(sms_res),
            payment_id=payment_id,
            membership_id=membership_id,
        )
    elif sms_res is None:
        pass
    elif getattr(sms_res, 'ok', False):
        _record_notify(
            member=member,
            channel='sms',
            kind=sms_kind,
            status='sent',
            ref_key=pay_key,
            recipient=getattr(sms_res, 'phone', '') or getattr(member, 'phone', '') or '',
            detail=getattr(sms_res, 'batch_id', '') or '',
            payment_id=payment_id,
            membership_id=membership_id,
        )
    elif getattr(sms_res, 'skipped', False):
        _record_notify(
            member=member,
            channel='sms',
            kind=sms_kind,
            status='skipped',
            ref_key=pay_key,
            recipient=getattr(member, 'phone', '') or '',
            detail=getattr(sms_res, 'reason', '') or 'skipped',
            payment_id=payment_id,
            membership_id=membership_id,
        )
    else:
        _record_notify(
            member=member,
            channel='sms',
            kind=sms_kind,
            status='failed',
            ref_key=pay_key,
            recipient=getattr(member, 'phone', '') or '',
            detail=getattr(sms_res, 'reason', '') or getattr(sms_res, 'error', '') or 'sms_failed',
            payment_id=payment_id,
            membership_id=membership_id,
        )

    if kind == 'new':
        ty_res = _safe(
            send_member_sms,
            member,
            KIND_THANK_YOU,
            context=ctx,
            ref_key=f'thank_you:{pay_key}',
            membership=membership,
            payment=payment,
        )
        out['thank_you'] = ty_res if not isinstance(ty_res, BaseException) else None
        if isinstance(ty_res, BaseException):
            _record_notify(
                member=member,
                channel='sms',
                kind=KIND_THANK_YOU,
                status='failed',
                ref_key=f'thank_you:{pay_key}',
                recipient=getattr(member, 'phone', '') or '',
                detail=_exc_detail(ty_res),
                payment_id=payment_id,
                membership_id=membership_id,
            )
        elif ty_res is not None and getattr(ty_res, 'ok', False):
            _record_notify(
                member=member,
                channel='sms',
                kind=KIND_THANK_YOU,
                status='sent',
                ref_key=f'thank_you:{pay_key}',
                recipient=getattr(ty_res, 'phone', '') or getattr(member, 'phone', '') or '',
                detail=getattr(ty_res, 'batch_id', '') or '',
                payment_id=payment_id,
                membership_id=membership_id,
            )
        elif ty_res is not None and getattr(ty_res, 'skipped', False):
            _record_notify(
                member=member,
                channel='sms',
                kind=KIND_THANK_YOU,
                status='skipped',
                ref_key=f'thank_you:{pay_key}',
                recipient=getattr(member, 'phone', '') or '',
                detail=getattr(ty_res, 'reason', '') or 'skipped',
                payment_id=payment_id,
                membership_id=membership_id,
            )

    to_email = _member_email(member)
    if member_email_allowed(event) and to_email:
        email_res = _safe(
            send_member_notify_email,
            member,
            sms_kind,
            context=ctx,
            payment=payment,
            membership=membership,
        )
        sale_subject = _member_email_subject(
            sms_kind, ctx, invoice_attached=payment is not None
        )
        if email_res is True:
            out['email'] = True
            _record_notify(
                member=member,
                channel='email',
                kind=sms_kind,
                status='sent',
                ref_key=pay_key,
                recipient=to_email,
                subject=sale_subject,
                detail='professional html (+invoice if sale)',
                payment_id=payment_id,
                membership_id=membership_id,
            )
        elif isinstance(email_res, BaseException):
            _record_notify(
                member=member,
                channel='email',
                kind=sms_kind,
                status='failed',
                ref_key=pay_key,
                recipient=to_email,
                subject=sale_subject,
                detail=_exc_detail(email_res),
                payment_id=payment_id,
                membership_id=membership_id,
            )
        else:
            _record_notify(
                member=member,
                channel='email',
                kind=sms_kind,
                status='failed',
                ref_key=pay_key,
                recipient=to_email,
                subject=sale_subject,
                detail='send_member_notify_email returned False',
                payment_id=payment_id,
                membership_id=membership_id,
            )

        if kind == 'new' and member_email_allowed('thank_you'):
            ty_email = _safe(
                send_member_notify_email,
                member,
                KIND_THANK_YOU,
                context=ctx,
                membership=membership,
            )
            ty_subject = _member_email_subject(KIND_THANK_YOU, ctx)
            if ty_email is True:
                out['thank_you_email'] = True
                _record_notify(
                    member=member,
                    channel='email',
                    kind=KIND_THANK_YOU,
                    status='sent',
                    ref_key=f'thank_you:{pay_key}',
                    recipient=to_email,
                    subject=ty_subject,
                    detail='thank_you html',
                    payment_id=payment_id,
                    membership_id=membership_id,
                )
            elif isinstance(ty_email, BaseException):
                _record_notify(
                    member=member,
                    channel='email',
                    kind=KIND_THANK_YOU,
                    status='failed',
                    ref_key=f'thank_you:{pay_key}',
                    recipient=to_email,
                    subject=ty_subject,
                    detail=_exc_detail(ty_email),
                    payment_id=payment_id,
                    membership_id=membership_id,
                )
    elif member_email_allowed(event) and not to_email:
        _record_notify(
            member=member,
            channel='email',
            kind=sms_kind,
            status='skipped',
            ref_key=pay_key,
            detail='member has no email',
            payment_id=payment_id,
            membership_id=membership_id,
        )
    elif not member_email_allowed(event):
        _record_notify(
            member=member,
            channel='email',
            kind=sms_kind,
            status='skipped',
            ref_key=pay_key,
            recipient=to_email,
            detail='notify_gates member_email_allowed off',
            payment_id=payment_id,
            membership_id=membership_id,
        )

    if owner_email_allowed(event):
        owner_line = (
            f"{'New member' if kind == 'new' else kind.title()}: {ctx['NAME']} — "
            f"Rs. {ctx['AMOUNT']} — {ctx['PLAN']} ({ctx['START']} → {ctx['END']})"
        )
        subject = (
            f'New member: {ctx["NAME"]}'
            if kind == 'new'
            else f'Payment ({kind}): {ctx["NAME"]}'
        )
        owner_res = _safe(_send_owner_email, subject, owner_line)
        if owner_res is True:
            out['owner_email'] = True
            _record_notify(
                member=member,
                channel='owner_email',
                kind=sms_kind,
                status='sent',
                ref_key=pay_key,
                subject=subject,
                detail=owner_line,
                payment_id=payment_id,
                membership_id=membership_id,
            )
        elif isinstance(owner_res, BaseException):
            _record_notify(
                member=member,
                channel='owner_email',
                kind=sms_kind,
                status='failed',
                ref_key=pay_key,
                subject=subject,
                detail=_exc_detail(owner_res),
                payment_id=payment_id,
                membership_id=membership_id,
            )
        else:
            _record_notify(
                member=member,
                channel='owner_email',
                kind=sms_kind,
                status='failed',
                ref_key=pay_key,
                subject=subject,
                detail='owner email not recorded',
                payment_id=payment_id,
                membership_id=membership_id,
            )

    return out


def _run_notify_after_sale_job(
    *,
    member_id: int,
    kind: str,
    membership_id: int | None,
    payment_id: int | None,
    ref_key: str,
):
    close_old_connections()
    try:
        from members.models import Member, MemberMembership, PaymentHistory

        member = Member.all_objects.filter(pk=member_id).first()
        if not member:
            _record_notify(
                channel='email',
                kind='sale_job',
                status='failed',
                ref_key=ref_key,
                detail=f'member {member_id} missing',
                payment_id=payment_id,
                membership_id=membership_id,
            )
            return
        membership = (
            MemberMembership.all_objects.filter(pk=membership_id).first()
            if membership_id
            else None
        )
        payment = PaymentHistory.all_objects.filter(pk=payment_id).first() if payment_id else None
        notify_after_sale(
            member,
            kind=kind,
            membership=membership,
            payment=payment,
        )
    except Exception as exc:
        logger.exception(
            'Background notify_after_sale failed member=%s kind=%s',
            member_id,
            kind,
        )
        _record_notify(
            channel='email',
            kind='sale_job',
            status='failed',
            ref_key=ref_key,
            detail=_exc_detail(exc),
            payment_id=payment_id,
            membership_id=membership_id,
        )
    finally:
        close_old_connections()


def schedule_notify_after_sale(
    member,
    *,
    kind: str,
    membership=None,
    payment=None,
) -> dict[str, Any]:
    """
    Prefer this from sale views: runs after commit in a daemon thread.
    Under tests, runs synchronously so assertions stay deterministic.
    """
    member_id = getattr(member, 'pk', None)
    membership_id = getattr(membership, 'pk', None)
    payment_id = getattr(payment, 'pk', None)
    ref_key = str(payment_id or f'{member_id}:{kind}:{timezone.now().date()}')

    if _running_tests() or not member_id:
        return notify_after_sale(
            member,
            kind=kind,
            membership=membership,
            payment=payment,
        )

    _record_notify(
        member=member,
        channel='email',
        kind='sale_job',
        status='queued',
        ref_key=ref_key,
        recipient=_member_email(member) or (getattr(member, 'phone', '') or ''),
        detail=f'background notify queued kind={kind}',
        payment_id=payment_id,
        membership_id=membership_id,
    )

    def _enqueue():
        thread = threading.Thread(
            target=_run_notify_after_sale_job,
            kwargs={
                'member_id': member_id,
                'kind': kind,
                'membership_id': membership_id,
                'payment_id': payment_id,
                'ref_key': ref_key,
            },
            name=f'notify-sale-{member_id}-{kind}',
            daemon=True,
        )
        thread.start()

    if transaction.get_connection().in_atomic_block:
        transaction.on_commit(_enqueue)
    else:
        _enqueue()
    return {'queued': True, 'ref_key': ref_key, 'kind': kind}


# Client requirement: membership expiry SMS at these exact offsets before end_date.
DUE_SMS_DAYS_BEFORE = (15, 7, 1)


def run_due_sms(*, days_before: int | tuple[int, ...] | list[int] | None = None) -> dict[str, int]:
    """
    TextBee due SMS for memberships ending in exactly N days (always on; not gated by Allow SMS).

    Default ``days_before`` is ``DUE_SMS_DAYS_BEFORE`` (15, 7, 1).
    Each stage uses its own ``ref_key`` so all three can send once per membership.
    """
    from datetime import timedelta

    from members.models import MemberMembership
    from members.utils.member_sms import KIND_DUE, context_from_sale, send_member_sms
    from members.utils.notify_gates import member_sms_allowed

    result = {'sent': 0, 'skipped': 0, 'failed': 0}
    if not member_sms_allowed('expiry'):
        result['skipped'] = -1
        return result

    if days_before is None:
        offsets: tuple[int, ...] = DUE_SMS_DAYS_BEFORE
    elif isinstance(days_before, int):
        offsets = (days_before,)
    else:
        offsets = tuple(int(d) for d in days_before)

    today = timezone.localdate()
    for days in offsets:
        target = today + timedelta(days=days)
        qs = (
            MemberMembership.all_objects.filter(end_date=target)
            .exclude(status=MemberMembership.STATUS_TRANSFERRED)
            .select_related('member', 'package')
        )
        for membership in qs:
            member = membership.member
            ctx = context_from_sale(member, membership=membership)
            ctx['DUE_DATE'] = ctx.get('END') or target.strftime('%d-%m-%Y')
            # Include days stage so 15 → 7 → 1 are not collapsed by MemberSmsLog uniq.
            ref = f'due:{membership.pk}:{days}:{target.isoformat()}'
            res = send_member_sms(
                member,
                KIND_DUE,
                context=ctx,
                ref_key=ref,
                membership=membership,
            )
            if res.ok:
                result['sent'] += 1
                _record_notify(
                    member=member,
                    channel='sms',
                    kind=KIND_DUE,
                    status='sent',
                    ref_key=ref,
                    recipient=member.phone or '',
                    detail=res.batch_id or '',
                    membership_id=membership.pk,
                )
            elif res.skipped:
                result['skipped'] += 1
                _record_notify(
                    member=member,
                    channel='sms',
                    kind=KIND_DUE,
                    status='skipped',
                    ref_key=ref,
                    recipient=member.phone or '',
                    detail=getattr(res, 'reason', '') or 'skipped',
                    membership_id=membership.pk,
                )
            else:
                result['failed'] += 1
                _record_notify(
                    member=member,
                    channel='sms',
                    kind=KIND_DUE,
                    status='failed',
                    ref_key=ref,
                    recipient=member.phone or '',
                    detail=getattr(res, 'reason', '') or 'failed',
                    membership_id=membership.pk,
                )
    return result


def run_birthday_sms() -> dict[str, int]:
    """Birthday SMS and email (always on), via notify_gates. Deduped per member per year."""
    from django.db.models import Q

    from members.models import Member, MemberSmsLog
    from members.utils.member_email import send_member_notify_email
    from members.utils.member_sms import KIND_BIRTHDAY, send_member_sms
    from members.utils.notify_gates import member_email_allowed, member_sms_allowed

    result = {'sent': 0, 'skipped': 0, 'failed': 0, 'email_sent': 0}
    sms_ok = member_sms_allowed('birthday')
    email_ok = member_email_allowed('birthday')
    if not sms_ok and not email_ok:
        result['skipped'] = -1
        return result

    today = timezone.localdate()
    year = today.year
    dob_q = Q(dob__month=today.month, dob__day=today.day)
    if today.month == 2 and today.day == 28 and (
        year % 4 != 0 or (year % 100 == 0 and year % 400 != 0)
    ):
        dob_q = dob_q | Q(dob__month=2, dob__day=29)

    from members.models import MemberNotifyLog

    already = set(
        MemberSmsLog.objects.filter(
            kind=KIND_BIRTHDAY, ref_key=str(year)
        ).values_list('member_id', flat=True)
    )
    already_emailed = set(
        MemberNotifyLog.objects.filter(
            channel=MemberNotifyLog.CHANNEL_EMAIL,
            kind=KIND_BIRTHDAY,
            status=MemberNotifyLog.STATUS_SENT,
            ref_key=str(year),
        ).values_list('member_id', flat=True)
    )
    qs = Member.all_objects.filter(dob_q)

    for member in qs:
        ctx = {'NAME': (member.name or '').strip() or 'Member'}
        if sms_ok and member.pk not in already:
            res = send_member_sms(
                member,
                KIND_BIRTHDAY,
                context=ctx,
                ref_key=str(year),
            )
            if res.ok:
                result['sent'] += 1
                _record_notify(
                    member=member,
                    channel='sms',
                    kind=KIND_BIRTHDAY,
                    status='sent',
                    ref_key=str(year),
                    recipient=member.phone or '',
                    detail=res.batch_id or '',
                )
            elif res.skipped:
                result['skipped'] += 1
                _record_notify(
                    member=member,
                    channel='sms',
                    kind=KIND_BIRTHDAY,
                    status='skipped',
                    ref_key=str(year),
                    recipient=member.phone or '',
                    detail=getattr(res, 'reason', '') or 'skipped',
                )
            else:
                result['failed'] += 1
                _record_notify(
                    member=member,
                    channel='sms',
                    kind=KIND_BIRTHDAY,
                    status='failed',
                    ref_key=str(year),
                    recipient=member.phone or '',
                    detail=getattr(res, 'reason', '') or 'failed',
                )
        if email_ok and _member_email(member) and member.pk not in already_emailed:
            email_res = _safe(send_member_notify_email, member, KIND_BIRTHDAY, context=ctx)
            bday_subject = _member_email_subject(KIND_BIRTHDAY, ctx)
            if email_res is True:
                result['email_sent'] += 1
                _record_notify(
                    member=member,
                    channel='email',
                    kind=KIND_BIRTHDAY,
                    status='sent',
                    ref_key=str(year),
                    recipient=_member_email(member),
                    subject=bday_subject,
                )
            elif isinstance(email_res, BaseException):
                _record_notify(
                    member=member,
                    channel='email',
                    kind=KIND_BIRTHDAY,
                    status='failed',
                    ref_key=str(year),
                    recipient=_member_email(member),
                    subject=bday_subject,
                    detail=_exc_detail(email_res),
                )
    return result


def maybe_run_member_sms_daily() -> dict[str, Any]:
    """
    Optional desk/EXE backup for due + birthday notify.
    On Render (web), skip — production uses pg_cron (due + birthday clocks in notify_schedule).
    Safe to call often; MemberSmsLog dedupes SMS.
    """
    from django.conf import settings as dj_settings

    from members.utils.notify_gates import member_email_allowed, member_sms_allowed

    out: dict[str, Any] = {'due': {}, 'birthday': {}, 'skipped': False, 'reason': ''}
    try:
        # Web app: login must not run the full due/birthday job (latency + retries).
        if getattr(dj_settings, 'IS_ON_RENDER', False):
            out['skipped'] = True
            out['reason'] = 'render_uses_cron'
            return out
        if (
            not member_sms_allowed('expiry')
            and not member_sms_allowed('birthday')
            and not member_email_allowed('birthday')
        ):
            out['skipped'] = True
            out['reason'] = 'notify_gates_off'
            return out
        out['due'] = run_due_sms()  # 15, 7, 1 days before expiry
        out['birthday'] = run_birthday_sms()
        from members.utils.attendance_followup_sms import run_followup_sms

        out['followup'] = run_followup_sms()
    except Exception:
        logger.exception('maybe_run_member_sms_daily failed')
        out['skipped'] = True
        out['reason'] = 'error'
    return out
