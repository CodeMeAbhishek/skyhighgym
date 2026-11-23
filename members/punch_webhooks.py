"""
Punch ingest webhook from skyhighgym-punch (ADMS ATTLOG forwarder).

POST /webhooks/punch/
Header: X-Punch-Token: <PUNCH_WEBHOOK_TOKEN>
Body JSON (single):
  { "pin", "punched_at", "device_sn?", "status?", "verify_type?", "raw_line?", "id?" }
Or batch:
  { "punches": [ {...}, ... ] }
"""

from __future__ import annotations

import json
import logging
import secrets

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from members.utils.punch_ingest import ingest_punch

logger = logging.getLogger(__name__)


def _token_ok(request) -> bool:
    expected = (getattr(settings, 'PUNCH_WEBHOOK_TOKEN', '') or '').strip()
    if not expected:
        return False
    provided = (
        request.headers.get('X-Punch-Token')
        or request.META.get('HTTP_X_PUNCH_TOKEN')
        or ''
    ).strip()
    if not provided:
        auth = (request.headers.get('Authorization') or '').strip()
        if auth.lower().startswith('bearer '):
            provided = auth[7:].strip()
    if not provided:
        return False
    return secrets.compare_digest(provided, expected)


def _ingest_one(item: dict) -> dict:
    source_id = (
        item.get('id')
        or item.get('source_event_id')
        or item.get('event_id')
        or ''
    )
    result = ingest_punch(
        pin=item.get('pin') or item.get('PIN') or '',
        punched_at=item.get('punched_at') or item.get('timestamp') or '',
        device_sn=item.get('device_sn') or item.get('sn') or '',
        status=item.get('status', 0),
        verify_type=item.get('verify_type', item.get('verify', 0)),
        raw_line=item.get('raw_line') or '',
        source_event_id=str(source_id or ''),
    )
    return result


@csrf_exempt
@require_POST
def punch_webhook(request):
    """POST /webhooks/punch/ — receive punches from the ADMS forwarder."""
    if not (getattr(settings, 'PUNCH_WEBHOOK_TOKEN', '') or '').strip():
        logger.warning('Punch webhook rejected: PUNCH_WEBHOOK_TOKEN not configured')
        return JsonResponse({'error': 'webhook not configured'}, status=503)

    if not _token_ok(request):
        logger.warning('Punch webhook rejected: invalid token')
        return JsonResponse({'error': 'unauthorized'}, status=401)

    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return JsonResponse({'error': f'invalid json: {exc}'}, status=400)

    if not isinstance(payload, dict):
        return JsonResponse({'error': 'body must be a JSON object'}, status=400)

    items = payload.get('punches')
    if items is None:
        items = [payload]
    if not isinstance(items, list) or not items:
        return JsonResponse({'error': 'punches list is empty'}, status=400)

    results = []
    errors = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append({'index': idx, 'error': 'item must be an object'})
            continue
        try:
            results.append(_ingest_one(item))
        except ValueError as exc:
            errors.append({'index': idx, 'error': str(exc)})
        except Exception as exc:  # noqa: BLE001 — surface per-row failure
            logger.exception('Punch ingest failed at index %s', idx)
            errors.append({'index': idx, 'error': str(exc)})

    status = 200 if results and not errors else (207 if results else 400)
    return JsonResponse(
        {
            'ok': bool(results) and not errors,
            'processed': len(results),
            'results': results,
            'errors': errors,
        },
        status=status,
    )
