"""
WhatsApp Cloud API helpers (desk / EXE outbound templates).

When WHATSAPP_ENABLED + token + phone number ID are set, staff can send
approved templates. Otherwise the UI keeps web.whatsapp.com click-to-chat.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Optional, Sequence

import requests
from django.conf import settings
from django.utils import timezone

from gym_manager.brand import gym_branch, gym_name

logger = logging.getLogger(__name__)


@dataclass
class WhatsAppResult:
    ok: bool
    message: str
    message_id: str = ''
    raw: Optional[dict] = None


def whatsapp_api_ready() -> bool:
    """True when desk can send Cloud API template messages."""
    if not getattr(settings, 'WHATSAPP_ENABLED', False):
        return False
    return bool(
        getattr(settings, 'WHATSAPP_ACCESS_TOKEN', '')
        and getattr(settings, 'WHATSAPP_PHONE_NUMBER_ID', '')
    )


def normalize_india_phone(raw: Any) -> str:
    """
    Return digits-only E.164-style India mobile without '+': 91XXXXXXXXXX.
    Raises ValueError if invalid.
    """
    if raw is None:
        raise ValueError('No phone number available.')
    raw_s = str(raw).strip()
    phone = re.sub(r'\D', '', raw_s)
    # Float-like strings from Excel (e.g. "9409089120.0")
    if '.' in raw_s and len(phone) == 11 and phone.endswith('0'):
        phone = phone[:-1]
    if len(phone) == 10:
        phone = '91' + phone
    if phone.startswith('0') and len(phone) == 11:
        phone = '91' + phone[1:]
    if len(phone) != 12 or not phone.startswith('91'):
        raise ValueError(
            'Invalid phone number format. Use a valid 10-digit Indian mobile.'
        )
    return phone


def _messages_url() -> str:
    version = (getattr(settings, 'WHATSAPP_API_VERSION', None) or 'v22.0').lstrip('/')
    phone_id = settings.WHATSAPP_PHONE_NUMBER_ID
    return f'https://graph.facebook.com/{version}/{phone_id}/messages'


def _auth_headers(json_content: bool = True) -> dict:
    headers = {'Authorization': f'Bearer {settings.WHATSAPP_ACCESS_TOKEN}'}
    if json_content:
        headers['Content-Type'] = 'application/json'
    return headers


def _parse_graph_error(resp: requests.Response) -> str:
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}
    err = (data.get('error') or {}) if isinstance(data, dict) else {}
    detail = err.get('message') or resp.text or f'HTTP {resp.status_code}'
    code = err.get('code')
    return f'WhatsApp API error{f" ({code})" if code else ""}: {detail}'


def upload_document(
    file_bytes: bytes,
    filename: str,
    mime_type: str = 'application/pdf',
    timeout: int | None = None,
) -> WhatsAppResult:
    """
    Upload a PDF (or other document) to WhatsApp media; returns media id in message_id.
    """
    if not whatsapp_api_ready():
        return WhatsAppResult(
            ok=False,
            message='WhatsApp API is not configured (enable + token + phone number ID).',
        )
    if not file_bytes:
        return WhatsAppResult(ok=False, message='Empty PDF; nothing to upload.')

    version = (getattr(settings, 'WHATSAPP_API_VERSION', None) or 'v22.0').lstrip('/')
    phone_id = settings.WHATSAPP_PHONE_NUMBER_ID
    url = f'https://graph.facebook.com/{version}/{phone_id}/media'
    timeout = timeout if timeout is not None else int(getattr(settings, 'WHATSAPP_TIMEOUT', 20))
    safe_name = (filename or 'invoice.pdf').replace('"', '')

    try:
        resp = requests.post(
            url,
            headers=_auth_headers(json_content=False),
            data={'messaging_product': 'whatsapp', 'type': mime_type},
            files={'file': (safe_name, file_bytes, mime_type)},
            timeout=timeout,
        )
    except requests.RequestException as e:
        logger.exception('WhatsApp media upload failed: %s', e)
        return WhatsAppResult(ok=False, message=f'Network error uploading PDF: {e}')

    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}

    if resp.status_code >= 400:
        msg = _parse_graph_error(resp)
        logger.warning('WhatsApp media upload failed: %s', msg)
        return WhatsAppResult(ok=False, message=msg, raw=data if isinstance(data, dict) else None)

    media_id = ''
    if isinstance(data, dict):
        media_id = str(data.get('id') or '')
    if not media_id:
        return WhatsAppResult(ok=False, message='WhatsApp media upload returned no id.', raw=data)

    return WhatsAppResult(
        ok=True,
        message='Media uploaded.',
        message_id=media_id,
        raw=data if isinstance(data, dict) else None,
    )


def send_template(
    to_phone: str,
    template_name: str,
    body_params: Sequence[str] | None = None,
    language: str | None = None,
    timeout: int | None = None,
    document_media_id: str | None = None,
    document_filename: str | None = None,
) -> WhatsAppResult:
    """
    Send an approved WhatsApp template to `to_phone` (91XXXXXXXXXX or +91...).

    Optional DOCUMENT header: pass document_media_id from upload_document().
    """
    if not whatsapp_api_ready():
        return WhatsAppResult(
            ok=False,
            message='WhatsApp API is not configured (enable + token + phone number ID).',
        )
    try:
        to = normalize_india_phone(to_phone)
    except ValueError as e:
        return WhatsAppResult(ok=False, message=str(e))

    lang = (language or getattr(settings, 'WHATSAPP_TEMPLATE_LANG', 'en') or 'en').strip()
    name = (template_name or '').strip()
    if not name:
        return WhatsAppResult(ok=False, message='Template name is empty.')

    components = []
    if document_media_id:
        doc = {'id': str(document_media_id)}
        if document_filename:
            doc['filename'] = str(document_filename)
        components.append({
            'type': 'header',
            'parameters': [{'type': 'document', 'document': doc}],
        })

    params = [str(p) for p in (body_params or []) if p is not None and str(p) != '']
    if params:
        components.append({
            'type': 'body',
            'parameters': [{'type': 'text', 'text': p} for p in params],
        })

    payload = {
        'messaging_product': 'whatsapp',
        'to': to,
        'type': 'template',
        'template': {
            'name': name,
            'language': {'code': lang},
        },
    }
    if components:
        payload['template']['components'] = components

    timeout = timeout if timeout is not None else int(getattr(settings, 'WHATSAPP_TIMEOUT', 20))

    try:
        resp = requests.post(
            _messages_url(),
            json=payload,
            headers=_auth_headers(json_content=True),
            timeout=timeout,
        )
    except requests.RequestException as e:
        logger.exception('WhatsApp API request failed: %s', e)
        return WhatsAppResult(ok=False, message=f'Network error contacting WhatsApp: {e}')

    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}

    if resp.status_code >= 400:
        msg = _parse_graph_error(resp)
        logger.warning('WhatsApp send failed to %s: %s', to, msg)
        return WhatsAppResult(ok=False, message=msg, raw=data if isinstance(data, dict) else None)

    msg_id = ''
    if isinstance(data, dict):
        messages = data.get('messages') or []
        if messages and isinstance(messages[0], dict):
            msg_id = str(messages[0].get('id') or '')
    return WhatsAppResult(
        ok=True,
        message='WhatsApp message sent.',
        message_id=msg_id,
        raw=data if isinstance(data, dict) else None,
    )


# Automated cadence: 30 days before, 15 days before, on expiry day
REMINDER_STAGES = (30, 15, 0)


def reminder_stage_for_end_date(end_date, today=None) -> int | None:
    """Return 30, 15, or 0 if end_date matches today's cadence; else None."""
    if not end_date:
        return None
    today = today or timezone.now().date()
    days_left = (end_date - today).days
    if days_left in REMINDER_STAGES:
        return days_left
    return None


def _end_date_label(membership) -> str:
    """{{4}} = end date only (stage text lives in each Meta template)."""
    end = getattr(membership, 'end_date', None) if membership else None
    if not end:
        return 'soon'
    return end.strftime('%d-%m-%Y')


def template_name_for_stage(stage: int | None) -> str:
    """Pick which of the 3 reminder templates to send."""
    if stage == 30:
        return getattr(settings, 'WHATSAPP_TEMPLATE_REMINDER_30', 'membership_reminder_30')
    if stage == 0:
        return getattr(settings, 'WHATSAPP_TEMPLATE_REMINDER_0', 'membership_reminder_0')
    # 15-day template also used for manual sends / nearest middle stage
    if stage == 15 or stage is None:
        return (
            getattr(settings, 'WHATSAPP_TEMPLATE_REMINDER_15', '')
            or getattr(settings, 'WHATSAPP_TEMPLATE_REMINDER', 'membership_reminder_15')
        )
    # Manual send with a detected stage from end_date
    return getattr(settings, 'WHATSAPP_TEMPLATE_REMINDER_15', 'membership_reminder_15')


def pick_reminder_membership(member, membership=None):
    """Prefer explicit membership; else latest Gym or PP by end_date."""
    if membership is not None:
        return membership
    latest = None
    for m in member.memberships.all():
        mtype = getattr(m, 'membership_type', None)
        if mtype not in ('Gym', 'Personal Programme'):
            continue
        if latest is None or (m.end_date or m.start_date) > (latest.end_date or latest.start_date):
            latest = m
    return latest


def send_membership_reminder(member, membership=None, stage: int | None = None) -> WhatsAppResult:
    """
    Three Meta templates (30 / 15 / 0). Body vars for each:
      {{1}} name  {{2}} gym  {{3}} branch  {{4}} end date (dd Mon yyyy)

    stage: 30 | 15 | 0. If None, infer from end_date when it matches cadence;
    otherwise use the 15-day template for manual button sends.
    """
    membership = pick_reminder_membership(member, membership)
    if stage is None and membership is not None:
        stage = reminder_stage_for_end_date(getattr(membership, 'end_date', None))
    if stage is None:
        stage = 15  # manual fallback template
    template = template_name_for_stage(stage)
    body = [
        member.name or 'Member',
        gym_name(),
        gym_branch(),
        _end_date_label(membership),
    ]
    return send_template(member.phone, template, body_params=body)


def send_birthday_wish(member) -> WhatsAppResult:
    """
    Template body vars:
      {{1}} name  {{2}} gym  {{3}} branch
    """
    template = getattr(settings, 'WHATSAPP_TEMPLATE_BIRTHDAY', 'birthday_wish')
    body = [
        member.name or 'Member',
        gym_name(),
        gym_branch(),
    ]
    return send_template(member.phone, template, body_params=body)


def is_renewal_invoice(member, payment) -> bool:
    """True if member already has an earlier non-refund payment (renewal vs first join)."""
    from members.models import PaymentHistory

    return (
        PaymentHistory.all_objects.filter(member=member, refers_to__isnull=True)
        .exclude(pk=payment.pk)
        .exists()
    )


def send_invoice_whatsapp(
    member,
    payment,
    pdf_bytes: bytes,
    *,
    bill_no: str = '',
    amount_label: str = '',
    period_label: str = '',
    filename: str | None = None,
) -> WhatsAppResult:
    """
    Send invoice PDF via Utility template with DOCUMENT header.

    Welcome (first payment) vs renewal templates:
      {{1}} name  {{2}} gym  {{3}} branch  {{4}} bill no  {{5}} amount  {{6}} period
    """
    if not getattr(member, 'phone', None):
        return WhatsAppResult(ok=False, message='Member has no phone number on file.')

    renewal = is_renewal_invoice(member, payment)
    template = (
        getattr(settings, 'WHATSAPP_TEMPLATE_INVOICE_RENEWAL', 'invoice_renewal')
        if renewal
        else getattr(settings, 'WHATSAPP_TEMPLATE_INVOICE_WELCOME', 'invoice_welcome')
    )
    safe_name = filename or f'Invoice_{getattr(member, "reg_no", "member")}.pdf'
    upload = upload_document(pdf_bytes, safe_name)
    if not upload.ok:
        return upload

    body = [
        member.name or 'Member',
        gym_name(),
        gym_branch(),
        str(bill_no or payment.pk),
        str(amount_label or ''),
        str(period_label or 'your membership period'),
    ]
    result = send_template(
        member.phone,
        template,
        body_params=body,
        document_media_id=upload.message_id,
        document_filename=safe_name,
    )
    if result.ok:
        kind = 'renewal' if renewal else 'welcome'
        result.message = f'WhatsApp {kind} invoice sent.'
    return result
