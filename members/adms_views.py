"""
ADMS (PUSH protocol) endpoints for the eSSL X2008 readers, reached only via the adms-proxy Worker.

Device → server uploads (POST cdata.aspx?table=...):
  ATTLOG   PIN<TAB>DateTime<TAB>Status<TAB>Verify<TAB>WorkCode<TAB>Reserved
  OPERLOG  'USER PIN=..<TAB>Name=..<TAB>Pri=..<TAB>Card=..' lines (+ 'OPLOG ...' operation-log lines)
  BIODATA  'BIODATA Pin=..<TAB>No=..<TAB>Index=..<TAB>..<TAB>Type=9<TAB>..<TAB>Tmp=..' (sent by itself after an enrollment)

Server → device: DeviceCommandQueue rows served as 'C:<cmd_id>:<command>' on getrequest polls;
results come back on devicecmd.aspx.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
from functools import wraps

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt

from members.utils.punch_ingest import ingest_punch

logger = logging.getLogger(__name__)


def _from_proxy(view):
    """
    Reject device traffic that did not come through the adms-proxy Worker (it adds X-ADMS-Proxy-Secret).

    Only the secret's SHA-256 is configured here (ADMS_PROXY_SECRET_SHA256); the secret itself lives in
    the Worker. Answers 403, not 'OK', so a real reader keeps its data and retries if this is ever
    misconfigured. Not enforced while the setting is empty.
    """
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        expected = getattr(settings, 'ADMS_PROXY_SECRET_SHA256', '')
        if expected:
            given = hashlib.sha256(request.headers.get('X-ADMS-Proxy-Secret', '').encode()).hexdigest()
            if not hmac.compare_digest(given, expected):
                logger.warning('ADMS %s %s rejected: missing/invalid proxy secret', request.method, request.path)
                return HttpResponse('Forbidden', status=403, content_type='text/plain')
        return view(request, *args, **kwargs)
    return wrapper


@csrf_exempt
@_from_proxy
def adms_getrequest(request):
    """Device polls here every few seconds; serve the oldest PENDING DeviceCommandQueue row, else OK."""
    from django.utils import timezone
    from members.models import Device, DeviceCommandQueue

    sn = request.GET.get('SN', '')
    if not sn:
        return HttpResponse('OK', content_type='text/plain')

    device = Device.objects.filter(serial_number=sn).first()
    if not device:
        return HttpResponse('OK', content_type='text/plain')

    Device.objects.filter(pk=device.pk).update(last_seen_at=timezone.now())

    # Fallback only: readers normally report every result on devicecmd.aspx within ~1 s.
    # A SENT row still without a result when the reader polls again becomes ASSUMED (unconfirmed).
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

    queued = DeviceCommandQueue.objects.filter(device=device, status=DeviceCommandQueue.STATUS_PENDING).first()
    if queued:
        DeviceCommandQueue.objects.filter(pk=queued.pk).update(
            status=DeviceCommandQueue.STATUS_SENT,
            sent_at=timezone.now(),
        )
        return HttpResponse(f'C:{queued.cmd_id}:{queued.cmd_body}', content_type='text/plain')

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
@_from_proxy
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


def _registered_device(sn: str):
    """Active Device for this serial, or None — /iclock/ is unauthenticated, so unknown serials are ignored."""
    from members.models import Device
    return Device.objects.filter(serial_number=sn, is_active=True).first() if sn else None


def _members_by_pin(pins: list[str]) -> dict:
    """Batch find_member_by_pin: mapping → client_id → phone (door PIN SSOT)."""
    from members.models import DeviceUserMapping, Member
    from members.utils.phone import phone_lookup_candidates
    from members.utils.punch_ingest import find_member_by_pin

    found = {}
    unique_pins = list(dict.fromkeys(p for p in pins if p))
    for mapping in DeviceUserMapping.objects.filter(
        device_user_id__in=unique_pins, is_active=True, member__isnull=False,
    ).select_related('member'):
        found.setdefault(mapping.device_user_id, mapping.member)

    missing = [pin for pin in unique_pins if pin not in found]
    if missing:
        candidates = {c for pin in missing for c in phone_lookup_candidates(pin)}
        by_client = {
            (m.client_id or '').strip(): m
            for m in Member.all_objects.filter(client_id__in=candidates)
            if (m.client_id or '').strip()
        }
        for pin in missing:
            for cand in phone_lookup_candidates(pin):
                member = by_client.get(cand)
                if member:
                    found[pin] = member
                    break

    still_missing = [pin for pin in unique_pins if pin not in found]
    for pin in still_missing:
        member = find_member_by_pin(pin)
        if member:
            found[pin] = member
    return found


def _handle_operlog(body: str, sn: str) -> int:
    """
    Store the reader's user records from an OPERLOG upload ('USER PIN=..<TAB>Name=..<TAB>Pri=..<TAB>Card=..').

    Readers send these after 'DATA QUERY USERINFO' and when a user changes on the reader.
    'OPLOG ...' operation-log lines are ignored. Returns number of users stored.
    """
    from members.models import DevicePinUser

    device = _registered_device(sn)
    if device is None:
        logger.warning('ADMS OPERLOG from unregistered sn=%r ignored', sn)
        return 0

    users = []
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line[:5].upper() != 'USER ':
            continue
        fields = _kv_fields(line[5:])
        if fields.get('pin'):
            users.append(fields)
    if not users:
        return 0

    members = _members_by_pin([u['pin'] for u in users])
    for fields in users:
        try:
            privilege = int(fields.get('pri') or fields.get('privilege') or 0)
        except ValueError:
            privilege = 0
        DevicePinUser.objects.update_or_create(
            device_sn=device.serial_number,
            pin=fields['pin'],
            defaults={
                'device': device,
                'name': fields.get('name', '')[:100],
                'privilege': privilege,
                'card_no': fields.get('card', '')[:64],
                'matched_member': members.get(fields['pin']),
                'device_fields': {
                    k: v for k, v in fields.items() if k not in ('pin', 'name', 'pri', 'privilege', 'passwd', 'card')
                },
            },
        )
    return len(users)


def _kv_fields(line: str) -> dict:
    """'Pin=1<TAB>Type=9<TAB>Tmp=..' → {'pin': '1', 'type': '9', 'tmp': '..'} (keys lower-cased)."""
    fields = {}
    for part in line.split('\t'):
        key, sep, value = part.partition('=')
        if sep:
            fields[key.strip().lower()] = value.strip()
    return fields


MAX_RELAY_PER_UPLOAD = 5  # an enrollment uploads one face; bigger uploads are reader dumps


def _parse_biodata(body: str, sn: str) -> list[tuple[str, dict]]:
    """(device's own field string, parsed fields) for each complete 'BIODATA Pin=..<TAB>..<TAB>Tmp=..' line."""
    parsed = []
    for raw_line in body.splitlines():
        line = raw_line.strip()
        if line[:8].upper() == 'BIODATA ':
            line = line[8:].strip()
        fields = _kv_fields(line)
        try:
            fields['type'] = int(fields.get('type', ''))
            fields['no'] = int(fields.get('no') or 0)
            fields['index'] = int(fields.get('index') or 0)
        except ValueError:
            fields['type'] = None
        if fields.get('pin') and fields.get('tmp') and fields['type'] is not None:
            parsed.append((line, fields))
        elif line:
            logger.warning('ADMS BIODATA unparsed line sn=%s: %.150s', sn, line.split('Tmp=')[0].split('tmp=')[0])
    return parsed


def _handle_biodata(body: str, sn: str) -> int:
    """
    Store face/fingerprint templates a reader uploaded; relay new enrollments to every other active reader.

    A reader uploads one face by itself right after an enrollment — that is relayed as
    'DATA UPDATE BIODATA <device's own fields>'. While answering a DATA QUERY it dumps every stored
    face: those are stored only, otherwise both readers overwrite each other's faces with thousands
    of commands (happened live 2026-12-02). Members blocked in SHG are never relayed.
    Returns number of templates relayed.
    """
    import hashlib

    from members.models import Device, DeviceBioTemplate, DeviceCommandQueue
    from members.utils.device_access import _enroll_cmd_body, queue_raw_command
    from members.utils.punch_ingest import find_member_by_pin

    source = _registered_device(sn)
    if source is None:
        logger.warning('ADMS BIODATA from unregistered sn=%r ignored', sn)
        return 0

    templates = _parse_biodata(body, sn)
    answering_query = DeviceCommandQueue.objects.filter(
        device=source, status=DeviceCommandQueue.STATUS_SENT, cmd_body__startswith='DATA QUERY',
    ).exists()
    relay = not answering_query and len(templates) <= MAX_RELAY_PER_UPLOAD
    if templates and not relay and not answering_query:
        logger.warning('ADMS BIODATA sn=%s sent %d templates at once: stored, not relayed', sn, len(templates))
    targets = list(Device.objects.filter(is_active=True).exclude(pk=source.pk)) if relay else []
    relayed = 0

    for line, fields in templates:
        pin = fields['pin']
        digest = hashlib.sha1(fields['tmp'].encode('utf-8')).hexdigest()
        key = dict(device=source, pin=pin, bio_type=fields['type'], bio_no=fields['no'], bio_index=fields['index'])
        if DeviceBioTemplate.objects.filter(template_hash=digest, **key).exists():
            continue  # same template re-uploaded — already relayed
        DeviceBioTemplate.objects.update_or_create(
            **key, defaults={'raw_line': line, 'template_hash': digest},
        )
        if not relay:
            continue

        member = find_member_by_pin(pin)
        if member is not None and member.is_device_blocked:
            logger.warning('ADMS BIODATA pin=%s from sn=%s not relayed: member is blocked', pin, sn)
            continue
        for target in targets:
            if member is not None:
                # User record first, so the template has a user to attach to on the target.
                queue_raw_command(target, _enroll_cmd_body(pin, member.name))
            queue_raw_command(target, f'DATA UPDATE BIODATA {line}')
        relayed += 1

    return relayed


@csrf_exempt
@_from_proxy
def adms_punch(request):
    """Reader uploads (POST cdata.aspx?table=ATTLOG|OPERLOG|BIODATA)."""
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

    # ── OPERLOG (user records + operation log) ───────────────────────────────
    if table.upper() == 'OPERLOG':
        try:
            _handle_operlog(request.body.decode('utf-8', errors='replace'), sn)
        except Exception as exc:
            logger.warning('ADMS OPERLOG error sn=%s: %s', sn, exc)
        return HttpResponse('OK')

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
