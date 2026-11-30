"""
ADMS endpoint for eSSL X2008 biometric device.

The device POSTs tab-delimited ATTLOG lines to /iclock/cdata.aspx?table=ATTLOG
Each line:  PIN\tDateTime\tStatus\tVerify\tWorkCode\tReserved\n
Example:    1234\t2026-11-30 09:15:03\t0\t1\t0\t0
"""

from __future__ import annotations

import logging

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from members.utils.punch_ingest import ingest_punch

logger = logging.getLogger(__name__)


@csrf_exempt
def adms_punch(request):
    """Handle ADMS ATTLOG POST from eSSL device."""
    if request.method == 'GET':
        # Device polls this endpoint on startup; just return OK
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
                logger.info('ADMS punch saved pin=%s sn=%s member_id=%s', pin, sn, result.get('member_id'))
            else:
                duplicate += 1
        except Exception as exc:
            logger.warning('ADMS punch error pin=%s: %s', pin, exc)
            errors += 1

    logger.info('ADMS ATTLOG sn=%s lines: created=%d duplicate=%d errors=%d', sn, created, duplicate, errors)
    return HttpResponse('OK')
