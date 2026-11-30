"""
ADMS endpoint for eSSL X2008 biometric device.

The device POSTs tab-delimited ATTLOG lines to /iclock/cdata.aspx?table=ATTLOG
Each line:  PIN\tDateTime\tStatus\tVerify\tWorkCode\tReserved\n
Example:    1234\t2026-11-30 09:15:03\t0\t1\t0\t0
"""

from __future__ import annotations

import logging
import threading

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from members.utils.punch_ingest import ingest_punch

logger = logging.getLogger(__name__)

# Set to True to request full log upload on next device poll.
# The device will POST all stored ATTLOG records, then this resets to False.
_request_full_upload = False
_upload_lock = threading.Lock()


@csrf_exempt
def adms_getrequest(request):
    """Device polls this every 30s. Respond with commands or empty."""
    global _request_full_upload
    with _upload_lock:
        if _request_full_upload:
            _request_full_upload = False
            logger.warning('ADMS: requesting full ATTLOG upload from device')
            return HttpResponse('C:DATA:ATTLOG', content_type='text/plain')
    return HttpResponse('OK', content_type='text/plain')


@csrf_exempt
def adms_trigger_upload(request):
    """POST /iclock/trigger-upload/ — set flag so next device poll requests full ATTLOG dump."""
    if request.method != 'POST':
        return HttpResponse(status=405)
    global _request_full_upload
    with _upload_lock:
        _request_full_upload = True
    return HttpResponse('queued', content_type='text/plain')


@csrf_exempt
def adms_punch(request):
    """Handle ADMS ATTLOG POST from eSSL device."""
    if request.method == 'GET':
        return HttpResponse('OK')

    if request.method != 'POST':
        return HttpResponse(status=405)

    table = request.GET.get('table', '')
    sn = request.GET.get('SN', '')

    if table != 'ATTLOG':
        # Device sends other tables (OPERLOG etc.) — acknowledge silently
        return HttpResponse('OK')

    try:
        body = request.body.decode('utf-8', errors='replace')
    except Exception:
        return HttpResponse('OK')

    created = 0
    duplicate = 0
    errors = 0

    for raw_line in body.splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        parts = raw_line.split('\t')
        if len(parts) < 2:
            errors += 1
            continue
        pin = parts[0].strip()
        punched_at = parts[1].strip()
        status = int(parts[2]) if len(parts) > 2 and parts[2].strip().isdigit() else 0
        verify = int(parts[3]) if len(parts) > 3 and parts[3].strip().isdigit() else 0

        try:
            result = ingest_punch(
                pin=pin,
                punched_at=punched_at,
                device_sn=sn,
                status=status,
                verify_type=verify,
                raw_line=raw_line,
            )
            if result.get('created'):
                created += 1
            else:
                duplicate += 1
        except Exception as exc:
            logger.warning('ADMS punch error pin=%s: %s', pin, exc)
            errors += 1

    if errors:
        logger.warning('ADMS ATTLOG sn=%s errors=%d created=%d', sn, errors, created)
    return HttpResponse('OK')
