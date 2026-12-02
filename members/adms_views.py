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

    Priority:
    1. Oldest PENDING row in DeviceCommandQueue (live push commands — user enroll/delete/block)
    2. pending_command field on Device (legacy pull commands — C:DATA:ATTLOG, C:DATA:USERINFO)
    3. Return OK if nothing pending.
    """
    from django.utils import timezone
    from members.models import Device, DeviceCommandQueue

    sn = request.GET.get('SN', '')
    if not sn:
        return HttpResponse('OK', content_type='text/plain')

    device = Device.objects.filter(serial_number=sn).first()
    if not device:
        return HttpResponse('OK', content_type='text/plain')

    Device.objects.filter(pk=device.pk).update(last_seen_at=timezone.now())

    # Mark SENT commands as ASSUMED when device polls again after picking them up.
    # This firmware doesn't call devicecmd.aspx for USERINFO commands — no real ACK.
    # STATUS_ASSUMED = "device re-polled so command was likely executed, but unconfirmed."
    # To verify actual device state, trigger a USERINFO sync from the Devices page.
    now = timezone.now()
    from members.models import DeviceCommandLog
    stale_sent = DeviceCommandQueue.objects.filter(
        device=device,
        status=DeviceCommandQueue.STATUS_SENT,
        sent_at__lt=now,  # served before this poll = device has had it already
    )
    stale_log_ids = list(stale_sent.values_list('linked_log_id', flat=True).distinct())
    stale_sent.update(status=DeviceCommandQueue.STATUS_ASSUMED, acked_at=now)
    if stale_log_ids:
        for log_id in stale_log_ids:
            if log_id and not DeviceCommandQueue.objects.filter(
                linked_log_id=log_id, status=DeviceCommandQueue.STATUS_FAILED
            ).exists():
                DeviceCommandLog.objects.filter(pk=log_id).update(
                    status=DeviceCommandLog.STATUS_SENT
                )

    # 1. Check DeviceCommandQueue first (push commands with per-command tracking)
    queued = DeviceCommandQueue.objects.filter(device=device, status=DeviceCommandQueue.STATUS_PENDING).first()
    if queued:
        DeviceCommandQueue.objects.filter(pk=queued.pk).update(
            status=DeviceCommandQueue.STATUS_SENT,
            sent_at=timezone.now(),
        )
        response_text = f'C:{queued.cmd_id}:{queued.cmd_body}'
        logger.info('ADMS getrequest SN=%s → queue cmd_id=%s: %s', sn, queued.cmd_id, queued.cmd_body[:60])
        return HttpResponse(response_text, content_type='text/plain')

    # 2. Fall back to legacy single-slot pending_command (pull commands)
    if device.pending_command:
        command = device.pending_command
        Device.objects.filter(pk=device.pk).update(pending_command='')
        logger.info('ADMS getrequest SN=%s → pending_command: %s', sn, command)
        return HttpResponse(command, content_type='text/plain')

    return HttpResponse('OK', content_type='text/plain')


def _devicecmd_results(request) -> list[tuple[str, str]]:
    """
    (ID, Return) pairs a device reported, one body line per command: ID=<id>&Return=<code>&CMD=<name>.

    Devices send this as application/octet-stream, so Django leaves request.POST empty —
    the raw body must be parsed.
    """
    from urllib.parse import parse_qs

    results = []
    for line in request.body.decode('utf-8', errors='replace').splitlines():
        params = parse_qs(line.strip(), keep_blank_values=True)
        if 'ID' in params:
            results.append((params['ID'][0], params.get('Return', [''])[0]))
    if not results:
        cmd_id = request.GET.get('ID', '') or request.GET.get('CmdID', '')
        if cmd_id:
            results.append((cmd_id, request.GET.get('Return', '')))
    return results


@csrf_exempt
def adms_devicecmd(request):
    """
    Device reports command results here: POST /iclock/devicecmd.aspx?SN=<sn>

    Return >= 0 = success; negative = error (-1004 = command not supported by this firmware).
    """
    from django.utils import timezone
    from members.models import Device, DeviceCommandLog, DeviceCommandQueue

    sn = request.GET.get('SN', '')
    device = Device.objects.filter(serial_number=sn).first()
    if device is None:
        return HttpResponse('OK', content_type='text/plain')

    for cmd_id_str, ret_val_str in _devicecmd_results(request):
        try:
            cmd_id, ret_val = int(cmd_id_str), int(ret_val_str)
        except ValueError:
            logger.warning('ADMS devicecmd SN=%s unrecognised result ID=%r Return=%r', sn, cmd_id_str, ret_val_str)
            continue
        entry = DeviceCommandQueue.objects.filter(device=device, cmd_id=cmd_id).first()
        if entry is None:
            logger.warning('ADMS devicecmd SN=%s result for unknown CmdID=%s Return=%s', sn, cmd_id, ret_val)
            continue
        success = ret_val >= 0
        new_status = DeviceCommandQueue.STATUS_ACK if success else DeviceCommandQueue.STATUS_FAILED
        DeviceCommandQueue.objects.filter(pk=entry.pk).update(
            status=new_status,
            acked_at=timezone.now(),
            return_code=ret_val,
        )
        if entry.linked_log_id:
            if not success:
                # Failed ACK always wins — mark log as FAILED immediately.
                DeviceCommandLog.objects.filter(pk=entry.linked_log_id).update(
                    status=DeviceCommandLog.STATUS_FAILED,
                )
            else:
                # Only mark SENT if no sibling queue entries are still FAILED.
                still_failed = DeviceCommandQueue.objects.filter(
                    linked_log_id=entry.linked_log_id,
                    status=DeviceCommandQueue.STATUS_FAILED,
                ).exists()
                if not still_failed:
                    DeviceCommandLog.objects.filter(pk=entry.linked_log_id).update(
                        status=DeviceCommandLog.STATUS_SENT,
                    )
        if not success:
            logger.warning('ADMS devicecmd SN=%s CmdID=%s Return=%s FAILED: %.40s', sn, cmd_id, ret_val, entry.cmd_body)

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


def _kv_fields(line: str) -> dict:
    """'Pin=1<TAB>Type=9<TAB>Tmp=..' → {'pin': '1', 'type': '9', 'tmp': '..'} (keys lower-cased)."""
    fields = {}
    for part in line.split('\t'):
        key, sep, value = part.partition('=')
        if sep:
            fields[key.strip().lower()] = value.strip()
    return fields


def _handle_biodata(body: str, sn: str) -> int:
    """
    Store templates a device uploaded and relay each new one to every other active device.

    Line format (ZKTeco PUSH):
      BIODATA Pin=..<TAB>No=..<TAB>Index=..<TAB>Valid=..<TAB>Duress=..<TAB>Type=..<TAB>MajorVer=..<TAB>MinorVer=..<TAB>Format=..<TAB>Tmp=..
    The device's own field string is relayed verbatim as 'DATA UPDATE BIODATA <fields>'.
    Members blocked in SHG are never relayed. Returns number of templates relayed.
    """
    import hashlib

    from members.models import Device, DeviceBioTemplate
    from members.utils.device_access import _enroll_cmd_body, queue_raw_command
    from members.utils.punch_ingest import find_member_by_pin

    # Registered readers only: /iclock/ is unauthenticated, so an unknown serial must not reach the door readers.
    source = Device.objects.filter(serial_number=sn, is_active=True).first() if sn else None
    if source is None:
        logger.warning('ADMS BIODATA from unregistered sn=%r ignored', sn)
        return 0
    targets = list(Device.objects.filter(is_active=True).exclude(pk=source.pk))
    relayed = 0

    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line[:8].upper() == 'BIODATA ':
            line = line[8:].strip()
        fields = _kv_fields(line)
        pin, tmp = fields.get('pin', ''), fields.get('tmp', '')
        try:
            bio_type = int(fields.get('type', ''))
            bio_no = int(fields.get('no') or 0)
            bio_index = int(fields.get('index') or 0)
        except ValueError:
            bio_type = None
        if not pin or not tmp or bio_type is None:
            if line:
                preview = line.split('Tmp=')[0].split('tmp=')[0]
                logger.warning('ADMS BIODATA unparsed line sn=%s: %.150s', sn, preview)
            continue

        digest = hashlib.sha1(tmp.encode('utf-8')).hexdigest()
        key = dict(device=source, pin=pin, bio_type=bio_type, bio_no=bio_no, bio_index=bio_index)
        if DeviceBioTemplate.objects.filter(template_hash=digest, **key).exists():
            continue  # same template re-uploaded — already relayed
        DeviceBioTemplate.objects.update_or_create(
            **key, defaults={'raw_line': line, 'template_hash': digest},
        )

        member = find_member_by_pin(pin)
        if member is not None and member.is_device_blocked:
            logger.warning('ADMS BIODATA pin=%s from sn=%s not relayed: member is blocked', pin, sn)
            continue
        for target in targets:
            if member is not None:
                # Template is rejected if the user record is missing on the target; upsert it first.
                queue_raw_command(target, _enroll_cmd_body(pin, member.name))
            queue_raw_command(target, f'DATA UPDATE BIODATA {line}')
        relayed += 1

    return relayed


@csrf_exempt
def adms_punch(request):
    """Handle ADMS ATTLOG and USERINFO POST from eSSL device."""
    if request.method == 'GET':
        return HttpResponse('OK')
    if request.method != 'POST':
        return HttpResponse(status=405)

    table = request.GET.get('table', '')
    sn = request.GET.get('SN', '')

    # ── BIODATA (face/fingerprint templates) ─────────────────────────────────
    # Devices send table=BIODATA (uppercase) on their own right after an enrollment.
    if table.upper() == 'BIODATA':
        try:
            _handle_biodata(request.body.decode('utf-8', errors='replace'), sn)
        except Exception as exc:
            logger.warning('ADMS BIODATA error sn=%s: %s', sn, exc)
        return HttpResponse('OK')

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
