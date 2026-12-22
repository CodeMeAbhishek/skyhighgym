"""Owner/developer mobile inbox: durable logs for login, OTP, and SMS."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

OTP_BELL_COPY = 'Open SHG Photos and tap the notification bell to read the code.'
OTP_TTL_MINUTES = 5

PURPOSE_EXCEL = 'excel'
PURPOSE_REPORT = 'report'
PURPOSE_COUPON = 'coupon'
PURPOSE_PROFILE = 'profile'

PURPOSE_TITLES = {
    PURPOSE_EXCEL: 'Excel download OTP',
    PURPOSE_REPORT: 'Report download OTP',
    PURPOSE_COUPON: 'Coupon catalog OTP',
    PURPOSE_PROFILE: 'Profile change OTP',
}

SMS_KIND_LABELS = {
    'new': 'New membership payment',
    'renew': 'Renew / resale payment',
    'upgrade': 'Upgrade payment',
    'balance': 'Balance / collect dues',
    'thank_you': 'Thank you for visiting',
    'due': 'Membership due reminder',
    'birthday': 'Birthday wish',
    'followup': 'Attendance follow-up reminder',
}


def _client_ip(request) -> str | None:
    if request is None:
        return None
    forwarded = (request.META.get('HTTP_X_FORWARDED_FOR') or '').strip()
    if forwarded:
        return forwarded.split(',')[0].strip() or None
    return (request.META.get('REMOTE_ADDR') or '').strip() or None


def _user_agent(request) -> str:
    if request is None:
        return ''
    return (request.META.get('HTTP_USER_AGENT') or '')[:2000]


def owner_inbox_recipients():
    """Active gym owners and developer accounts."""
    from members.utils.owner_export import is_gym_owner_exporter

    User = get_user_model()
    users = []
    for user in User.objects.filter(is_active=True).iterator():
        try:
            if is_gym_owner_exporter(user):
                users.append(user)
        except Exception:
            continue
    return users


def _fanout(event, *, mark_read: bool = False) -> None:
    from members.models import OwnerNotification

    now = timezone.now() if mark_read else None
    for user in owner_inbox_recipients():
        try:
            OwnerNotification.objects.get_or_create(
                recipient=user,
                event=event,
                defaults={'read_at': now},
            )
        except IntegrityError:
            continue
        except Exception:
            logger.exception('Owner notification fan-out failed event=%s user=%s', event.pk, user.pk)


def record_event(
    *,
    kind: str,
    event: str,
    title: str,
    status: str = 'info',
    detail: str = '',
    actor=None,
    member=None,
    surface: str = '',
    request=None,
    source_key: str = '',
    otp_purpose: str = '',
    otp_code: str = '',
    expires_at=None,
    fanout: bool = True,
    mark_read: bool = False,
):
    from members.models import OwnerEventLog

    key = (source_key or '')[:96]
    if key:
        existing = OwnerEventLog.objects.filter(source_key=key).first()
        if existing is not None:
            return existing
    try:
        row = OwnerEventLog.objects.create(
            kind=kind,
            event=event,
            status=(status or 'info')[:16],
            title=(title or '')[:200],
            detail=(detail or '')[:4000],
            actor=actor if getattr(actor, 'pk', None) else None,
            member=member if getattr(member, 'pk', None) else None,
            surface=(surface or '')[:16],
            ip_address=_client_ip(request),
            user_agent=_user_agent(request),
            source_key=key,
            otp_purpose=(otp_purpose or '')[:24],
            otp_code=(otp_code or '')[:12],
            expires_at=expires_at,
        )
    except Exception:
        logger.exception('Failed to write OwnerEventLog kind=%s event=%s', kind, event)
        return None
    if fanout:
        _fanout(row, mark_read=mark_read)
    return row


def record_login_event(user, action: str, request=None, *, surface: str = 'web'):
    """Always persist login/logout. Fan-out only when Allow Login Alerts is on."""
    from gym_manager.brand import should_skip_login_notification
    from members.models import OwnerEventLog
    from members.utils.notify_gates import owner_login_email_allowed

    if not user:
        return None
    action = 'LOGOUT' if str(action).upper() == 'LOGOUT' else 'LOGIN'
    event = OwnerEventLog.EVENT_LOGOUT if action == 'LOGOUT' else OwnerEventLog.EVENT_LOGIN
    username = getattr(user, 'username', '') or 'user'
    ip = _client_ip(request) or 'Unknown'
    title = f'{"Logout" if action == "LOGOUT" else "Login"}: {username}'
    detail = f'{username} · {surface} · IP {ip}'
    skip_alert = should_skip_login_notification(user)
    alerts_on = False
    try:
        alerts_on = owner_login_email_allowed()
    except Exception:
        alerts_on = False
    fanout = (not skip_alert) and alerts_on
    return record_event(
        kind=OwnerEventLog.KIND_LOGIN,
        event=event,
        status=OwnerEventLog.STATUS_INFO,
        title=title,
        detail=detail,
        actor=user,
        surface=surface,
        request=request,
        fanout=fanout,
    )


def issue_owner_otp(*, request, purpose: str, actor=None, extra_detail: str = '') -> str:
    """Create a 6-digit OTP, log it, and fan it out to owner/developer inboxes."""
    import random

    from members.models import OwnerEventLog

    recipients = owner_inbox_recipients()
    if not recipients:
        raise RuntimeError('No gym owner or developer account can receive the verification code.')

    otp = f'{random.randint(100000, 999999)}'
    ttl = OTP_TTL_MINUTES
    expires = timezone.now() + timedelta(minutes=ttl)
    actor = actor or getattr(request, 'user', None)
    title = PURPOSE_TITLES.get(purpose, 'Verification OTP')
    who = getattr(actor, 'username', '') or 'owner'
    detail = f'{who} requested a code. Expires in {ttl} minutes.'
    if extra_detail:
        detail = f'{detail} {extra_detail}'.strip()
    record_event(
        kind=OwnerEventLog.KIND_OTP,
        event=OwnerEventLog.EVENT_OTP_ISSUED,
        status=OwnerEventLog.STATUS_INFO,
        title=title,
        detail=detail,
        actor=actor,
        surface='web',
        request=request,
        otp_purpose=purpose,
        otp_code=otp,
        expires_at=expires,
        fanout=True,
    )
    return otp


def _latest_open_otp(purpose: str, actor=None):
    from members.models import OwnerEventLog

    qs = OwnerEventLog.objects.filter(
        kind=OwnerEventLog.KIND_OTP,
        event=OwnerEventLog.EVENT_OTP_ISSUED,
        otp_purpose=purpose,
        otp_consumed_at__isnull=True,
    ).order_by('-created_at', '-id')
    if actor is not None and getattr(actor, 'pk', None):
        match = qs.filter(actor=actor).first()
        if match is not None:
            return match
    return qs.first()


def _consume_otp(row) -> None:
    if row is None or row.otp_consumed_at:
        return
    row.otp_consumed_at = timezone.now()
    row.save(update_fields=['otp_consumed_at'])


def log_otp_outcome(*, request, purpose: str, outcome: str, actor=None) -> None:
    from members.models import OwnerEventLog

    actor = actor or getattr(request, 'user', None)
    issued = _latest_open_otp(purpose, actor)
    title = PURPOSE_TITLES.get(purpose, 'Verification OTP')
    who = getattr(actor, 'username', '') or 'owner'
    if outcome == 'verified':
        event = OwnerEventLog.EVENT_OTP_VERIFIED
        status = OwnerEventLog.STATUS_VERIFIED
        label = 'verified'
        _consume_otp(issued)
    elif outcome == 'expired':
        event = OwnerEventLog.EVENT_OTP_EXPIRED
        status = OwnerEventLog.STATUS_EXPIRED
        label = 'expired'
        _consume_otp(issued)
    else:
        event = OwnerEventLog.EVENT_OTP_FAILED
        status = OwnerEventLog.STATUS_FAILED
        label = 'failed'
    record_event(
        kind=OwnerEventLog.KIND_OTP,
        event=event,
        status=status,
        title=f'{title} {label}',
        detail=f'{who} · {purpose}',
        actor=actor,
        surface='web',
        request=request,
        otp_purpose=purpose,
        fanout=True,
    )


def _mask_phone(phone: str) -> str:
    digits = ''.join(c for c in (phone or '') if c.isdigit())
    if len(digits) >= 4:
        return f'******{digits[-4:]}'
    return phone or ''


def _sms_body_from_result(member, kind: str, result, ref_key: str = '') -> str:
    body = (getattr(result, 'message', None) or '').strip()
    if body:
        return body
    try:
        from members.utils.member_sms import intended_sms_body

        return (intended_sms_body(member, kind, ref_key) or '').strip()
    except Exception:
        logger.exception('Failed to resolve SMS body for owner log')
        return ''


def parse_sms_source_key(source_key: str) -> tuple[str, str, str] | None:
    raw = (source_key or '').strip()
    if not raw.startswith('sms:'):
        return None
    parts = raw[4:].split(':', 2)
    if len(parts) < 3:
        return None
    return parts[0], parts[1], parts[2]


def sms_report_message_for_event(event) -> str:
    """Exact SMS Report body for an owner SMS event."""
    from members.models import MemberSmsLog, OwnerEventLog
    from members.utils.member_sms import intended_sms_body, message_body_for_sms_log

    if getattr(event, 'kind', '') != OwnerEventLog.KIND_SMS:
        return ''
    parsed = parse_sms_source_key(getattr(event, 'source_key', '') or '')
    member = getattr(event, 'member', None)
    kind = ''
    ref_key = ''
    if parsed:
        _member_id, kind, ref_key = parsed
    if member is not None and kind and ref_key:
        log = (
            MemberSmsLog.objects.filter(member_id=member.pk, kind=kind, ref_key=ref_key)
            .select_related('member')
            .first()
        )
        if log is not None:
            return (message_body_for_sms_log(log, persist=True) or '').strip()
        return (intended_sms_body(member, kind, ref_key) or '').strip()

    stored = (getattr(event, 'detail', None) or '').strip()
    if stored.startswith('Dear '):
        return stored
    if member is not None:
        label_to_kind = {label: key for key, label in SMS_KIND_LABELS.items()}
        for label, mapped in label_to_kind.items():
            if stored.startswith(label):
                return (intended_sms_body(member, mapped, '') or '').strip()
    return ''


def record_sms_outcome(member, kind: str, result, *, ref_key: str = '') -> None:
    """Log every SMS attempt and fan it out unless the member is hidden."""
    from members.models import OwnerEventLog

    if member is None:
        return
    hidden = bool(getattr(member, 'is_hidden', False))
    name = (getattr(member, 'name', None) or '').strip() or 'Member'
    label = SMS_KIND_LABELS.get(kind, kind)
    phone = _mask_phone(getattr(member, 'phone', '') or '')
    body = _sms_body_from_result(member, kind, result, ref_key)
    if getattr(result, 'ok', False):
        event = OwnerEventLog.EVENT_SMS_SENT
        status = OwnerEventLog.STATUS_SENT
        title = f'SMS delivered: {name}'
        detail = body or f'{label} · {phone}'
        if not body and getattr(result, 'batch_id', ''):
            detail = f'{detail} · {result.batch_id}'
    elif getattr(result, 'skipped', False):
        event = OwnerEventLog.EVENT_SMS_SKIPPED
        status = OwnerEventLog.STATUS_SKIPPED
        title = f'SMS skipped: {name}'
        reason = f'{label} · {getattr(result, "reason", "") or "skipped"} · {phone}'
        detail = f'{reason}\n\n{body}' if body else reason
    else:
        event = OwnerEventLog.EVENT_SMS_FAILED
        status = OwnerEventLog.STATUS_FAILED
        title = f'SMS failed: {name}'
        reason = f'{label} · {getattr(result, "reason", "") or "failed"} · {phone}'
        detail = f'{reason}\n\n{body}' if body else reason

    source_key = ''
    if event == OwnerEventLog.EVENT_SMS_SENT:
        source_key = f'sms:{getattr(member, "pk", "")}:{kind}:{ref_key}'[:96]

    record_event(
        kind=OwnerEventLog.KIND_SMS,
        event=event,
        status=status,
        title=title,
        detail=detail,
        member=member,
        source_key=source_key,
        fanout=not hidden,
    )


def serialize_notification(row) -> dict[str, Any]:
    event = row.event
    live = event.otp_is_live()
    detail = event.detail
    message = ''
    from members.models import OwnerEventLog

    if event.kind == OwnerEventLog.KIND_SMS:
        message = sms_report_message_for_event(event)
        if message:
            if event.event == OwnerEventLog.EVENT_SMS_SENT:
                detail = message
            elif message not in (detail or ''):
                detail = f'{detail}\n\n{message}'.strip() if detail else message
    payload = {
        'id': row.pk,
        'kind': event.kind,
        'event': event.event,
        'status': event.status,
        'title': event.title,
        'detail': detail,
        'message': message,
        'surface': event.surface,
        'created_at': timezone.localtime(event.created_at).isoformat(),
        'read': row.read_at is not None,
        'otp_live': live,
        'otp_code': event.otp_code if live else '',
        'expires_at': event.expires_at.isoformat() if event.expires_at else '',
        'member_id': event.member_id,
        'actor': getattr(event.actor, 'username', '') if event.actor_id else '',
    }
    return payload


def unread_badge_count(user) -> int:
    from members.models import OwnerEventLog, OwnerNotification

    qs = OwnerNotification.objects.filter(recipient=user, read_at__isnull=True)
    qs = qs.exclude(event__event=OwnerEventLog.EVENT_SMS_SKIPPED)
    try:
        from members.utils.notify_gates import owner_login_email_allowed

        if not owner_login_email_allowed():
            qs = qs.exclude(event__kind=OwnerEventLog.KIND_LOGIN)
    except Exception:
        qs = qs.exclude(event__kind=OwnerEventLog.KIND_LOGIN)
    return qs.count()
