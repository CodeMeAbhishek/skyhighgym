"""
Resend delivery webhooks → alert the gym Gmail on bounce/failure.

Configure in Resend dashboard:
  URL: https://app.skyhighgymgym.in/webhooks/resend/
  Events: email.bounced, email.failed
  Signing secret → RESEND_WEBHOOK_SECRET in env
"""

from __future__ import annotations

import json
import logging

from django.conf import settings
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseNotAllowed
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

logger = logging.getLogger(__name__)

_HANDLED_EVENTS = frozenset({'email.bounced', 'email.failed'})


def _verify_resend_payload(raw_body: bytes, headers) -> dict:
    """Verify Svix signature; return parsed event dict. Raises on failure."""
    secret = (getattr(settings, 'RESEND_WEBHOOK_SECRET', '') or '').strip()
    if not secret:
        raise ValueError('RESEND_WEBHOOK_SECRET is not configured')

    hdrs = {
        'svix-id': headers.get('svix-id') or headers.get('Svix-Id') or '',
        'svix-timestamp': headers.get('svix-timestamp') or headers.get('Svix-Timestamp') or '',
        'svix-signature': headers.get('svix-signature') or headers.get('Svix-Signature') or '',
    }
    if not all(hdrs.values()):
        raise ValueError('Missing svix webhook headers')

    try:
        from svix.webhooks import Webhook, WebhookVerificationError
    except ImportError as exc:
        raise ValueError('svix package is required for Resend webhooks') from exc

    try:
        verified = Webhook(secret).verify(raw_body, hdrs)
    except WebhookVerificationError as exc:
        raise ValueError(f'Invalid webhook signature: {exc}') from exc

    if isinstance(verified, dict):
        return verified
    return json.loads(raw_body.decode('utf-8'))


def _format_bounce_alert(event_type: str, data: dict) -> tuple[str, str]:
    to_list = data.get('to') or []
    if isinstance(to_list, str):
        to_list = [to_list]
    to_display = ', '.join(to_list) if to_list else '(unknown)'
    subject_orig = data.get('subject') or '(no subject)'
    tags = data.get('tags') or {}
    if not isinstance(tags, dict):
        tags = {}

    mail_type = tags.get('type') or tags.get('category') or 'email'
    reg_no = tags.get('reg_no') or ''
    member_id = tags.get('member_id') or ''
    payment_id = tags.get('payment_id') or ''
    plan_id = tags.get('plan_id') or ''

    if event_type == 'email.bounced':
        bounce = data.get('bounce') or {}
        reason = bounce.get('message') or bounce.get('type') or 'Message bounced'
        bounce_type = bounce.get('type') or ''
        label = 'bounced'
    else:
        failed = data.get('failed') or {}
        reason = failed.get('reason') or 'Send failed'
        bounce_type = ''
        label = 'failed'

    alert_subject = f'[SHG] Email {label}: {to_display}'
    lines = [
        f'A member-facing email {label} and could not be delivered.',
        '',
        f'Event: {event_type}',
        f'To: {to_display}',
        f'Original subject: {subject_orig}',
        f'Type: {mail_type}',
    ]
    if reg_no:
        lines.append(f'Reg No: {reg_no}')
    if member_id:
        lines.append(f'Member id: {member_id}')
    if payment_id:
        lines.append(f'Payment id: {payment_id}')
    if plan_id:
        lines.append(f'Plan id: {plan_id}')
    if bounce_type:
        lines.append(f'Bounce type: {bounce_type}')
    lines.extend(['', f'Reason: {reason}', '', 'Please check / update the member email address in SHG.'])
    return alert_subject, '\n'.join(lines)


def _bounce_member(data: dict):
    from members.models import Member

    tags = data.get('tags') or {}
    if not isinstance(tags, dict):
        tags = {}
    member_id = tags.get('member_id') or ''
    try:
        pk = int(str(member_id).strip())
    except (TypeError, ValueError):
        pk = None
    if pk:
        member = Member.all_objects.filter(pk=pk).first()
        if member is not None:
            return member
    to_list = data.get('to') or []
    if isinstance(to_list, str):
        to_list = [to_list]
    email = (to_list[0] if to_list else '') or ''
    email = str(email).strip()
    if email and '@' in email:
        return Member.all_objects.filter(email__iexact=email).first()
    return None


def _record_bounce_log(event_type: str, data: dict) -> None:
    from members.utils.member_notify import _record_notify

    to_list = data.get('to') or []
    if isinstance(to_list, str):
        to_list = [to_list]
    to_display = ', '.join(str(a) for a in to_list if a)[:254]
    subject_orig = (data.get('subject') or '')[:200]
    if event_type == 'email.bounced':
        bounce = data.get('bounce') or {}
        reason = bounce.get('message') or bounce.get('type') or 'Message bounced'
    else:
        failed = data.get('failed') or {}
        reason = failed.get('reason') or 'Send failed'
    _record_notify(
        member=_bounce_member(data),
        channel='email',
        kind='bounce',
        status='failed',
        recipient=to_display,
        subject=subject_orig or f'Email {event_type}',
        detail=str(reason)[:4000],
    )


def _send_gym_bounce_alert(event_type: str, data: dict) -> None:
    from members.utils.mail import gym_notify_email, send_system_mail

    try:
        _record_bounce_log(event_type, data)
    except Exception:
        logger.exception('Failed to record bounce on Email Report')

    gym = gym_notify_email()
    if not gym:
        logger.warning('Resend bounce webhook: no gym notify email configured')
        return
    subject, body = _format_bounce_alert(event_type, data)
    send_system_mail(
        subject=subject,
        message=body,
        recipient_list=[gym],
        fail_silently=False,
    )


@csrf_exempt
@require_POST
def resend_webhook(request):
    """POST /webhooks/resend/ — Resend delivery events."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])

    raw = request.body or b''
    try:
        event = _verify_resend_payload(raw, request.headers)
    except ValueError as exc:
        logger.warning('Resend webhook rejected: %s', exc)
        return HttpResponseBadRequest(str(exc))

    event_type = (event.get('type') or '').strip()
    if event_type not in _HANDLED_EVENTS:
        # Acknowledge other events so Resend does not retry forever
        return HttpResponse(status=204)

    data = event.get('data') or {}
    try:
        _send_gym_bounce_alert(event_type, data)
    except Exception:
        logger.exception('Failed to send gym bounce alert for %s', event_type)
        # Still 204 to avoid Resend retry storms for alert-send failures;
        # ops can replay from Resend dashboard if needed.
        return HttpResponse(status=204)

    return HttpResponse(status=204)
