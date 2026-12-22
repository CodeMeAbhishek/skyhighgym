"""
TextBee Android SIM SMS gateway client.

Default hosted API: https://api.textbee.dev
Self-host: set TEXTBEE_BASE_URL (e.g. https://sms.skyhighgym.fitness).

Auth header: x-api-key

Env:
  TEXTBEE_API_KEY   — API key (required to send / list devices)
  TEXTBEE_BASE_URL  — optional origin; empty → api.textbee.dev
  TEXTBEE_DEVICE_ID — optional; omit to use default / latest heartbeat device
  TEXTBEE_TIMEOUT   — HTTP timeout seconds (default 30)
  TEXTBEE_EMAIL / TEXTBEE_PASSWORD — optional; only for device-link approve (JWT)
  TEXTBEE_LOGIN_BYPASS_SECRET — optional shared secret so server login skips Turnstile
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

_DEFAULT_ORIGIN = 'https://api.textbee.dev'


@dataclass
class TextBeeResult:
    ok: bool
    message: str = ''
    batch_id: str = ''
    raw: dict[str, Any] | None = None


@dataclass
class TextBeeDevice:
    id: str
    name: str = ''
    brand: str = ''
    model: str = ''
    enabled: bool = True
    is_default: bool = False
    battery: int | None = None
    last_seen: str = ''
    raw: dict[str, Any] = field(default_factory=dict)


def textbee_configured() -> bool:
    return bool((getattr(settings, 'TEXTBEE_API_KEY', '') or '').strip())


def textbee_base_url() -> str:
    raw = (getattr(settings, 'TEXTBEE_BASE_URL', '') or '').strip().rstrip('/')
    return raw or _DEFAULT_ORIGIN


def textbee_api_v1(path: str) -> str:
    """Build absolute /api/v1/... URL under the configured origin."""
    base = textbee_base_url()
    p = path if path.startswith('/') else f'/{path}'
    if not p.startswith('/api/'):
        p = f'/api/v1{p}'
    return urljoin(base + '/', p.lstrip('/'))


def _api_headers(*, api_key: bool = True, bearer: str | None = None) -> dict[str, str]:
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    if bearer:
        headers['Authorization'] = f'Bearer {bearer}'
    elif api_key:
        key = (getattr(settings, 'TEXTBEE_API_KEY', '') or '').strip()
        if key:
            headers['x-api-key'] = key
    return headers


def _timeout() -> int:
    return int(getattr(settings, 'TEXTBEE_TIMEOUT', 30) or 30)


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
            message='TEXTBEE_API_KEY is not set. Add it to .env after creating a gateway key.',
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

    try:
        resp = requests.post(
            textbee_api_v1('/gateway/send-sms'),
            json=payload,
            headers=_api_headers(),
            timeout=_timeout(),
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
        if isinstance(err, dict):
            err = err.get('message') or err.get('error') or str(err)
        return TextBeeResult(
            ok=False,
            message=str(err)[:500],
            raw=data if isinstance(data, dict) else None,
        )

    # Prefer nested data when present
    payload_data = data.get('data') if isinstance(data.get('data'), dict) else data
    batch_id = str(
        (payload_data or {}).get('smsBatchId')
        or (payload_data or {}).get('batchId')
        or (payload_data or {}).get('id')
        or data.get('smsBatchId')
        or data.get('batchId')
        or data.get('id')
        or ''
    )
    return TextBeeResult(
        ok=True,
        message='Accepted by TextBee (check phone + delivery status).',
        batch_id=batch_id,
        raw=data if isinstance(data, dict) else None,
    )


def _parse_device(row: dict[str, Any]) -> TextBeeDevice:
    did = str(row.get('_id') or row.get('id') or '')
    battery = row.get('batteryPercentage')
    if battery is None:
        battery = row.get('battery')
    try:
        battery_i = int(battery) if battery is not None else None
    except (TypeError, ValueError):
        battery_i = None
    last = (
        row.get('lastSeenAt')
        or row.get('updatedAt')
        or row.get('lastHeartbeatAt')
        or ''
    )
    if hasattr(last, 'isoformat'):
        last = last.isoformat()
    return TextBeeDevice(
        id=did,
        name=str(row.get('name') or row.get('model') or 'Phone'),
        brand=str(row.get('brand') or ''),
        model=str(row.get('model') or ''),
        enabled=bool(row.get('enabled', True)),
        is_default=bool(row.get('isDefault') or row.get('default') or False),
        battery=battery_i,
        last_seen=str(last or ''),
        raw=row,
    )


def list_devices() -> tuple[list[TextBeeDevice], str]:
    """
    GET /gateway/devices. Returns (devices, error_message).
    error_message empty on success.
    """
    if not textbee_configured():
        return [], 'TEXTBEE_API_KEY is not set.'
    try:
        resp = requests.get(
            textbee_api_v1('/gateway/devices'),
            headers=_api_headers(),
            timeout=_timeout(),
        )
    except requests.RequestException as exc:
        logger.exception('TextBee list_devices failed')
        return [], f'Network error: {exc}'

    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        return [], f'Bad response HTTP {resp.status_code}'

    if resp.status_code >= 400:
        err = data.get('message') or data.get('error') or f'HTTP {resp.status_code}'
        if isinstance(err, dict):
            err = err.get('message') or str(err)
        return [], str(err)[:500]

    rows = data.get('data') if isinstance(data, dict) else None
    if rows is None:
        rows = data if isinstance(data, list) else []
    if isinstance(rows, dict):
        rows = rows.get('devices') or rows.get('items') or []
    if not isinstance(rows, list):
        rows = []
    return [_parse_device(r) for r in rows if isinstance(r, dict)], ''


def dashboard_login() -> tuple[str, str]:
    """
    Login with TEXTBEE_EMAIL + TEXTBEE_PASSWORD for device-link JWT flows.
    Returns (access_token, error).
    """
    email = (getattr(settings, 'TEXTBEE_EMAIL', '') or '').strip()
    password = (getattr(settings, 'TEXTBEE_PASSWORD', '') or '').strip()
    if not email or not password:
        return '', 'Set TEXTBEE_EMAIL and TEXTBEE_PASSWORD to approve phone pairing codes.'
    headers = _api_headers(api_key=False)
    payload = {
        'email': email,
        'password': password,
    }
    bypass = (getattr(settings, 'TEXTBEE_LOGIN_BYPASS_SECRET', '') or '').strip()
    if bypass:
        headers['x-textbee-login-bypass'] = bypass
    else:
        # Current production still accepts the Cloudflare dummy token until the
        # real Turnstile secret is installed and this bypass secret is set.
        payload['turnstileToken'] = 'XXXX.DUMMY.TOKEN.XXXX'
    try:
        resp = requests.post(
            textbee_api_v1('/auth/login'),
            json=payload,
            headers=headers,
            timeout=_timeout(),
        )
    except requests.RequestException as exc:
        return '', f'Network error: {exc}'
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        return '', f'Bad login response HTTP {resp.status_code}'
    if resp.status_code >= 400:
        err = data.get('message') or data.get('error') or f'HTTP {resp.status_code}'
        if isinstance(err, dict):
            err = err.get('message') or str(err)
        return '', str(err)[:500]
    token = ''
    if isinstance(data.get('data'), dict):
        token = str(data['data'].get('accessToken') or '')
    token = token or str(data.get('accessToken') or '')
    if not token:
        return '', 'Login succeeded but no access token returned.'
    return token, ''


def lookup_device_link(code: str) -> tuple[dict[str, Any] | None, str]:
    """GET /auth/device-links/:code with dashboard JWT."""
    token, err = dashboard_login()
    if err:
        return None, err
    clean = re.sub(r'[^A-Za-z0-9]', '', (code or '').strip())
    if len(clean) < 4:
        return None, 'Enter the pairing code shown on the phone.'
    try:
        resp = requests.get(
            textbee_api_v1(f'/auth/device-links/{clean}'),
            headers=_api_headers(api_key=False, bearer=token),
            timeout=_timeout(),
        )
    except requests.RequestException as exc:
        return None, f'Network error: {exc}'
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        return None, f'Bad response HTTP {resp.status_code}'
    if resp.status_code >= 400:
        err = data.get('message') or data.get('error') or f'HTTP {resp.status_code}'
        if isinstance(err, dict):
            err = err.get('message') or str(err)
        return None, str(err)[:500]
    payload = data.get('data') if isinstance(data.get('data'), dict) else data
    return (payload if isinstance(payload, dict) else {}), ''


def _device_link_code_parts(code: str) -> tuple[str, str]:
    """
    Return (path_code, typed_code).
    Path uses alphanumerics only; typedCode must match the app display (often ABCD-1234).
    """
    raw = (code or '').strip().upper()
    clean = re.sub(r'[^A-Za-z0-9]', '', raw)
    if not clean:
        return '', ''
    # Prefer user typing (with hyphen); else format 8-char codes as XXXX-XXXX.
    if re.fullmatch(r'[A-Z0-9]{4}-[A-Z0-9]{4}', raw):
        typed = raw
    elif len(clean) == 8:
        typed = f'{clean[:4]}-{clean[4:]}'
    else:
        typed = raw or clean
    return clean, typed


def approve_device_link(
    code: str,
    *,
    name: str = '',
    make_default: bool = True,
) -> tuple[bool, str]:
    """POST /auth/device-links/:code/approve action=new."""
    token, err = dashboard_login()
    if err:
        return False, err
    clean, typed = _device_link_code_parts(code)
    if len(clean) < 4:
        return False, 'Enter the pairing code shown on the phone.'
    body: dict[str, Any] = {'action': 'new', 'makeDefault': bool(make_default)}
    if (name or '').strip():
        body['name'] = name.strip()[:60]
    body['typedCode'] = typed
    try:
        resp = requests.post(
            textbee_api_v1(f'/auth/device-links/{clean}/approve'),
            json=body,
            headers=_api_headers(api_key=False, bearer=token),
            timeout=_timeout(),
        )
    except requests.RequestException as exc:
        return False, f'Network error: {exc}'
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        return False, f'Bad response HTTP {resp.status_code}'
    if resp.status_code >= 400:
        err = data.get('message') or data.get('error') or f'HTTP {resp.status_code}'
        if isinstance(err, dict):
            err = err.get('message') or str(err)
        return False, str(err)[:500]
    return True, 'Phone linked.'


# Back-compat for older imports/tests
TEXTBEE_SEND_URL = f'{_DEFAULT_ORIGIN}/api/v1/gateway/send-sms'
