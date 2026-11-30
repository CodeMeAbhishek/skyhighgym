"""
ADMS endpoint for eSSL X2008 biometric device.

ATTLOG push format (tab-separated):
  PIN  DateTime  Status  Verify  WorkCode  Reserved
  e.g. 9876543210  2026-11-30 09:15:03  0  1  0  0

USERINFO push format (tab-separated):
  PIN  Name  Privilege  Password  Card  GroupID  TimeZone  VerifyStyle
  e.g. 9876543210  Rahul Sharma  0        0     1       1       0

The server queues a command per Device row (pending_command field).
On the device's next getrequest poll, we serve and clear the command for that
specific SN — so each device gets its own instruction independently.
"""

from __future__ import annotations

import logging

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from members.utils.punch_ingest import ingest_punch

logger = logging.getLogger(__name__)


def _get_or_create_device(sn: str):
    """Return Device for this SN (create a placeholder if unknown)."""
    from members.models import Device
    if not sn:
        return None
    device, _ = Device.objects.get_or_create(
        serial_number=sn,
        defaults={'name': sn, 'is_active': True},
    )
    return device


@csrf_exempt
def adms_getrequest(request):
    """
    Device polls this endpoint every ~30s.

    If a pending_command is queued for this device in the DB, serve it and
    clear it so it's only sent once.  Otherwise respond OK.
    """
    from django.utils import timezone
    from members.models import Device

    sn = request.GET.get('SN', '')
    if sn:
        # Update last_seen and check for a queued command atomically
        rows = Device.objects.filter(serial_number=sn, pending_command__gt='')
        if rows.exists():
            device = rows.first()
            command = device.pending_command
            # Clear it now — device will execute and POST the result
            Device.objects.filter(pk=device.pk).update(
                pending_command='',
                last_seen_at=timezone.now(),
            )
            logger.info('ADMS getrequest SN=%s → sending command: %s', sn, command)
            return HttpResponse(command, content_type='text/plain')

        # No command — just touch last_seen
        Device.objects.filter(serial_number=sn).update(last_seen_at=timezone.now())

    return HttpResponse('OK', content_type='text/plain')


@csrf_exempt
def adms_trigger_upload(request):
    """POST /iclock/trigger-upload/ — queue a full ATTLOG dump for all active devices."""
    if request.method != 'POST':
        return HttpResponse(status=405)
    from members.models import Device
    updated = Device.objects.filter(is_active=True).update(pending_command='C:DATA:ATTLOG')
    logger.warning('ADMS trigger-upload queued for %d devices', updated)
    return HttpResponse(f'queued:{updated}', content_type='text/plain')


@csrf_exempt
def adms_trigger_userinfo(request):
    """
    POST /iclock/trigger-userinfo/ — queue a USERINFO fetch for all active devices.

    The next time each device polls /iclock/getrequest.aspx it will receive
    C:DATA:USERINFO and immediately POST all its enrolled users.
    """
    if request.method != 'POST':
        return HttpResponse(status=405)
    from members.models import Device
    updated = Device.objects.filter(is_active=True).update(pending_command='C:DATA:USERINFO')
    logger.info('ADMS trigger-userinfo queued for %d devices', updated)
    return HttpResponse(f'queued:{updated}', content_type='text/plain')


def _handle_userinfo(body: str, sn: str) -> tuple[int, int]:
    """
    Parse and store USERINFO lines pushed by the device.

    Returns (upserted, auto_matched).
    """
    from members.models import Device, DevicePinUser, Member
    from members.utils.device_mapping import ensure_member_device_mapping

    device = _get_or_create_device(sn)
    upserted = 0
    auto_matched = 0

    for raw_line in body.splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        parts = raw_line.split('\t')
        pin = (parts[0] or '').strip()
        name = (parts[1] if len(parts) > 1 else '').strip()
        try:
            privilege = int(parts[2]) if len(parts) > 2 and parts[2].strip().isdigit() else 0
        except (ValueError, IndexError):
            privilege = 0
        card_no = (parts[4] if len(parts) > 4 else '').strip()

        if not pin:
            continue

        obj, _ = DevicePinUser.objects.update_or_create(
            device_sn=sn,
            pin=pin,
            defaults={
                'device': device,
                'name': name,
                'card_no': card_no,
                'privilege': privilege,
            },
        )
        upserted += 1

        # Auto-match by name if not already linked
        if name and not obj.matched_member_id:
            parts_name = name.strip().split(None, 1)
            first = parts_name[0]
            last = parts_name[1] if len(parts_name) > 1 else ''
            member = None
            if last:
                member = Member.objects.filter(
                    first_name__iexact=first,
                    last_name__iexact=last,
                ).first()
            if not member:
                # Try combined 'name' field if model has it
                member = Member.objects.filter(name__iexact=name).first()
            if member:
                obj.matched_member = member
                obj.save(update_fields=['matched_member'])
                try:
                    ensure_member_device_mapping(
                        member,
                        device_user_id=pin,
                        device=device,
                        source='DEVICE_SYNC',
                    )
                    auto_matched += 1
                    logger.info(
                        'ADMS USERINFO auto-linked pin=%s name=%s → member #%s',
                        pin, name, member.pk,
                    )
                except Exception as exc:
                    logger.warning('ADMS USERINFO auto-link failed pin=%s: %s', pin, exc)

    return upserted, auto_matched


@csrf_exempt
def adms_punch(request):
    """Handle ADMS ATTLOG and USERINFO POST from eSSL device."""
    if request.method == 'GET':
        return HttpResponse('OK')
    if request.method != 'POST':
        return HttpResponse(status=405)

    table = request.GET.get('table', '')
    sn = request.GET.get('SN', '')

    # ── USERINFO ──────────────────────────────────────────────────────────────
    if table == 'USERINFO':
        try:
            body = request.body.decode('utf-8', errors='replace')
            upserted, matched = _handle_userinfo(body, sn)
            logger.info(
                'ADMS USERINFO sn=%s upserted=%d auto_matched=%d',
                sn, upserted, matched,
            )
        except Exception as exc:
            logger.warning('ADMS USERINFO error sn=%s: %s', sn, exc)
        return HttpResponse('OK')

    # ── Other tables (OPERLOG etc.) ───────────────────────────────────────────
    if table != 'ATTLOG':
        return HttpResponse('OK')

    # ── ATTLOG ────────────────────────────────────────────────────────────────
    try:
        body = request.body.decode('utf-8', errors='replace')
    except Exception:
        return HttpResponse('OK')

    created = duplicate = errors = 0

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
