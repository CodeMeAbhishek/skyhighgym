"""
TextBee (https://textbee.dev) — Android SIM SMS gateway client.

Hosted API: POST https://api.textbee.dev/api/v1/gateway/send-sms
Auth header: x-api-key

Env:
  TEXTBEE_API_KEY   — dashboard API key (required to send)
  TEXTBEE_DEVICE_ID — optional; omit to use default / latest heartbeat device
  TEXTBEE_TIMEOUT   — HTTP timeout seconds (default 30)
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

TEXTBEE_SEND_URL = 'https://api.textbee.dev/api/v1/gateway/send-sms'


@dataclass
class TextBeeResult:
    ok: bool
    message: str = ''
    batch_id: str = ''
    raw: dict[str, Any] | None = None


def textbee_configured() -> bool:
    return bool((getattr(settings, 'TEXTBEE_API_KEY', '') or '').strip())


def normalize_e164(phone: str, *, default_cc: str = '91') -> str:
    """Normalize to +E.164; bare 10-digit Indian mobiles get +91."""
    raw = (phone or '').strip()
    if not raw:
        return ''
    digits = re.sub(r'\D', '', raw)
    if raw.startswith('+') and len(digits) >= 10:
        return f'+{digits}'
    if len(digits) == 10 and default_cc == '91':
        return f'+91{digits}'
    if len(digits) == 12 and digits.startswith('91'):
        return f'+{digits}'
    if digits:
        return f'+{digits}'
    return ''


def send_sms(
    recipients: list[str] | str,
    message: str,
    *,
    device_id: str | None = None,
) -> TextBeeResult:
    """
    Queue SMS via TextBee. 200 = accepted by API (phone still must send).
    """
    if not textbee_configured():
        return TextBeeResult(
            ok=False,
            message='TEXTBEE_API_KEY is not set. Add it to .env after creating a key at textbee.dev.',
        )

    if isinstance(recipients, str):
        recipients = [recipients]
    normalized = []
    for r in recipients:
        n = normalize_e164(r)
        if n:
            normalized.append(n)
    if not normalized:
        return TextBeeResult(ok=False, message='No valid recipient phone numbers.')

    body = (message or '').strip()
    if not body:
        return TextBeeResult(ok=False, message='Message text is empty.')

    payload: dict[str, Any] = {
        'recipients': normalized,
        'message': body,
    }
    did = (device_id or getattr(settings, 'TEXTBEE_DEVICE_ID', '') or '').strip()
    if did:
        payload['deviceId'] = did

    headers = {
        'x-api-key': settings.TEXTBEE_API_KEY.strip(),
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    timeout = int(getattr(settings, 'TEXTBEE_TIMEOUT', 30) or 30)

    try:
        resp = requests.post(
            TEXTBEE_SEND_URL,
            json=payload,
            headers=headers,
            timeout=timeout,
        )
    except requests.RequestException as exc:
        logger.exception('TextBee request failed')
        return TextBeeResult(ok=False, message=f'Network error: {exc}')

    data: dict[str, Any] = {}
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {'raw': (resp.text or '')[:500]}

    if resp.status_code == 429:
        return TextBeeResult(
            ok=False,
            message='TextBee plan limit hit (daily/monthly). Free: 50/day, 300/month.',
            raw=data if isinstance(data, dict) else None,
        )

    if resp.status_code >= 400:
        err = (
            data.get('message')
            or data.get('error')
            or data.get('msg')
            or resp.text
            or f'HTTP {resp.status_code}'
        )
        return TextBeeResult(
            ok=False,
            message=str(err)[:500],
            raw=data if isinstance(data, dict) else None,
        )

    batch_id = str(
        data.get('smsBatchId')
        or data.get('batchId')
        or data.get('id')
        or ''
    )
    return TextBeeResult(
        ok=True,
        message='Accepted by TextBee (check phone + delivery status in dashboard).',
        batch_id=batch_id,
        raw=data if isinstance(data, dict) else None,
    )
