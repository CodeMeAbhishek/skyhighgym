"""Essl/device block + enroll helpers — software flag + command log + live ADMS push."""

from __future__ import annotations

from django.conf import settings

from members.models import DeviceCommandLog, DeviceUserMapping, Member


def device_commands_live() -> bool:
    return bool(getattr(settings, 'DEVICE_COMMANDS_LIVE', False))


def _member_pin(member: Member) -> str:
    """Door PIN for ADMS = client_id → active mapping → phone digits (not Reg No)."""
    from members.utils.device_mapping import member_reader_pin

    return member_reader_pin(member)


def _next_cmd_id(device) -> int:
    """Next monotonically-increasing cmd_id for a specific device."""
    from members.models import DeviceCommandQueue
    last = DeviceCommandQueue.objects.filter(device=device).order_by('-cmd_id').values_list('cmd_id', flat=True).first()
    return (last + 1) if last else 1


def queue_raw_command(device, cmd_body: str, linked_log: DeviceCommandLog | None = None):
    """Append one ADMS command to a device's queue; served on its next getrequest poll."""
    from django.db import transaction
    from members.models import Device, DeviceCommandQueue, DevicePinUser
    # Single-PIN roster queries: clear that PIN first so a deleted user does not linger
    # when the reader answers with an empty OPERLOG.
    if cmd_body.startswith('DATA QUERY USERINFO PIN='):
        pin = cmd_body.split('PIN=', 1)[1].split('\t', 1)[0].strip()
        if pin:
            DevicePinUser.objects.filter(device_sn=device.serial_number, pin=pin).delete()
    with transaction.atomic():
        # Lock device row so concurrent callers can't race on the same cmd_id.
        Device.objects.select_for_update().get(pk=device.pk)
        return DeviceCommandQueue.objects.create(
            device=device,
            cmd_id=_next_cmd_id(device),
            cmd_body=cmd_body,
            linked_log=linked_log,
        )


def request_reader_roster(device) -> None:
    """
    Ask a reader to upload its full user list (arrives as table=OPERLOG 'USER ...' lines).

    The stored roster is cleared first so users removed on the reader don't linger.
    """
    from members.models import DevicePinUser
    DevicePinUser.objects.filter(device_sn=device.serial_number).delete()
    queue_raw_command(device, 'DATA QUERY USERINFO')


def request_punch_reupload(device, hours: int | None = None, *, days: int | None = None) -> None:
    """Ask a reader to re-send punches; already-ingested punches are skipped.

    Prefer `days` (desk default is 30). `hours` kept for older callers.
    """
    from datetime import timedelta

    from django.utils import timezone
    end = timezone.localtime()  # reader clocks run on local time (IST)
    if days is not None:
        start = end - timedelta(days=max(1, int(days)))
    else:
        start = end - timedelta(hours=max(1, int(hours if hours is not None else 24)))
    fmt = '%Y-%m-%d %H:%M:%S'
    queue_raw_command(device, f'DATA QUERY ATTLOG StartTime={start.strftime(fmt)}\tEndTime={end.strftime(fmt)}')


def _push_to_all_devices(cmd_body: str, linked_log: DeviceCommandLog) -> int:
    """Queue cmd_body to all active devices. Returns number of devices queued."""
    from members.models import Device
    queued = 0
    for device in Device.objects.filter(is_active=True):
        queue_raw_command(device, cmd_body, linked_log)
        queued += 1
    return queued


def _enroll_cmd_body(pin: str, name: str) -> str:
    """New member or restore after hard-delete — TimeZone=1 grants access."""
    name_safe = (name or '').replace('\t', ' ')[:50]
    return f'DATA UPDATE USERINFO PIN={pin}\tName={name_safe}\tPrivilege=0\tPassword=\tCard=\tGroupID=1\tTimeZone=1\tVerifyStyle=0'


def _delete_cmd_body(pin: str) -> str:
    """Hard remove — phone change, member deleted. Wipes user record and biometric from device."""
    return f'DATA DELETE USERINFO PIN={pin}'


def _biodata_cmd_bodies(pin: str) -> list[str]:
    """Distinct DATA UPDATE BIODATA commands for every stored template of this PIN."""
    from members.models import DeviceBioTemplate

    bodies: list[str] = []
    seen: set[str] = set()
    for raw in DeviceBioTemplate.objects.filter(pin=pin).values_list('raw_line', flat=True):
        line = (raw or '').strip()
        if not line:
            continue
        body = line if line.startswith('DATA UPDATE BIODATA') else f'DATA UPDATE BIODATA {line}'
        if body in seen:
            continue
        seen.add(body)
        bodies.append(body)
    return bodies


def push_member_access(
    pin: str,
    name: str,
    linked_log: DeviceCommandLog | None = None,
    *,
    devices=None,
    include_biodata: bool = True,
) -> int:
    """
    Queue USERINFO (+ optional saved faces) to one or all active devices.
    Returns number of queue rows created.
    """
    from members.models import Device

    targets = list(devices) if devices is not None else list(Device.objects.filter(is_active=True))
    cmds = [_enroll_cmd_body(pin, name)]
    if include_biodata:
        cmds.extend(_biodata_cmd_bodies(pin))
    queued = 0
    for device in targets:
        for cmd in cmds:
            queue_raw_command(device, cmd, linked_log)
            queued += 1
    return queued


# ZK/eSSL Photo ID: JPG under ~15KB shows in the verify circle when Display User Photo is ON.
_USERPIC_MAX_BYTES = 14_000


def _jpeg_under_limit(image, max_bytes: int = _USERPIC_MAX_BYTES) -> bytes | None:
    """Square JPEG small enough for reader Photo ID."""
    from io import BytesIO

    from PIL import Image

    im = image.convert('RGB')
    for edge in (120, 100, 80, 64):
        frame = im.copy()
        frame.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        w, h = frame.size
        side = min(w, h)
        if side <= 0:
            continue
        left, top = (w - side) // 2, (h - side) // 2
        frame = frame.crop((left, top, left + side, top + side)).resize((edge, edge), Image.Resampling.LANCZOS)
        for quality in (85, 70, 55, 40):
            buf = BytesIO()
            frame.save(buf, format='JPEG', quality=quality, optimize=True)
            data = buf.getvalue()
            if len(data) <= max_bytes:
                return data
    return None


def member_userpic_jpeg_bytes(member: Member) -> bytes | None:
    """Download Cloudinary (or legacy) member photo and shrink for USERPIC."""
    import logging
    from io import BytesIO
    from urllib.request import Request, urlopen

    from PIL import Image, ImageOps

    from members.utils.member_photos import member_photo_display_url

    url = member_photo_display_url(member, width=400)
    if not url:
        return None
    try:
        with urlopen(Request(url, headers={'User-Agent': 'SHG-USERPIC/1'}), timeout=20) as resp:
            raw = resp.read()
        img = ImageOps.exif_transpose(Image.open(BytesIO(raw)))
        return _jpeg_under_limit(img)
    except Exception:
        logging.getLogger(__name__).exception(
            'USERPIC jpeg build failed member=%s', getattr(member, 'pk', None)
        )
        return None


def _userpic_cmd_body(pin: str, jpeg: bytes) -> str:
    import base64

    b64 = base64.b64encode(jpeg).decode('ascii')
    return f'DATA UPDATE USERPIC PIN={pin}\tFileName={pin}.jpg\tSize={len(b64)}\tContent={b64}'


def push_member_userpic(
    member: Member,
    linked_log: DeviceCommandLog | None = None,
    *,
    devices=None,
) -> int:
    """
    Queue Cloudinary profile photo as USERPIC to active readers.
    Requires DEVICE_COMMANDS_LIVE and a photo on the member. Returns queue rows.
    """
    from members.models import Device, GymProfileSettings

    if not device_commands_live():
        return 0
    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint:
        return 0
    pin = _member_pin(member)
    if not pin or not (getattr(member, 'photo_cloudinary_id', None) or '').strip():
        return 0
    jpeg = member_userpic_jpeg_bytes(member)
    if not jpeg:
        return 0
    body = _userpic_cmd_body(pin, jpeg)
    targets = list(devices) if devices is not None else list(Device.objects.filter(is_active=True))
    queued = 0
    for device in targets:
        queue_raw_command(device, body, linked_log)
        queued += 1
    return queued


def employee_userpic_jpeg_bytes(employee) -> bytes | None:
    """Download Cloudinary (or legacy) staff photo and shrink for USERPIC."""
    import logging
    from io import BytesIO
    from urllib.request import Request, urlopen

    from PIL import Image, ImageOps

    from members.utils.employee_photos import employee_photo_display_url

    url = employee_photo_display_url(employee, width=400)
    if not url:
        return None
    try:
        with urlopen(Request(url, headers={'User-Agent': 'SHG-USERPIC/1'}), timeout=20) as resp:
            raw = resp.read()
        img = ImageOps.exif_transpose(Image.open(BytesIO(raw)))
        return _jpeg_under_limit(img)
    except Exception:
        logging.getLogger(__name__).exception(
            'USERPIC jpeg build failed employee=%s', getattr(employee, 'pk', None)
        )
        return None


def push_employee_userpic(
    employee,
    linked_log: DeviceCommandLog | None = None,
    *,
    devices=None,
) -> int:
    """
    Queue the staff profile photo as USERPIC to active readers.
    Staff door PIN is the 10-digit mobile. Returns queue rows.
    """
    from members.models import Device, GymProfileSettings
    from members.utils.employee_device_access import employee_terminal_pin

    if not device_commands_live():
        return 0
    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint:
        return 0
    pin = employee_terminal_pin(employee)
    has_photo = bool((getattr(employee, 'photo_cloudinary_id', None) or '').strip()) or bool(
        getattr(employee, 'photo', None)
    )
    if not pin or not has_photo:
        return 0
    jpeg = employee_userpic_jpeg_bytes(employee)
    if not jpeg:
        return 0
    body = _userpic_cmd_body(pin, jpeg)
    targets = list(devices) if devices is not None else list(Device.objects.filter(is_active=True))
    queued = 0
    for device in targets:
        queue_raw_command(device, body, linked_log)
        queued += 1
    return queued


def clear_member_userpic(pin: str, linked_log: DeviceCommandLog | None = None) -> int:
    """Queue DATA DELETE USERPIC for a PIN on all active readers."""
    from members.models import Device

    if not device_commands_live() or not pin:
        return 0
    body = f'DATA DELETE USERPIC PIN={pin}'
    queued = 0
    for device in Device.objects.filter(is_active=True):
        queue_raw_command(device, body, linked_log)
        queued += 1
    return queued


def clear_pin_local_state(pin: str) -> None:
    """Forget SHG-side roster + saved faces for a PIN (permanent remove / phone change)."""
    if not pin:
        return
    from members.models import DeviceBioTemplate, DevicePinUser

    DeviceBioTemplate.objects.filter(pin=pin).delete()
    DevicePinUser.objects.filter(pin=pin).delete()


def remove_member_from_readers(
    member: Member,
    *,
    requested_by=None,
    detail: str = '',
    record_log: bool = True,
) -> DeviceCommandLog | None:
    """
    Cancel expiry blocks and, when configured, queue DATA DELETE USERINFO to every
    reader. Safe from UI, admin, shell, and Member pre_delete.

    When called from pre_delete, pass record_log=False: Django's deletion collector
    has already run, so a new DeviceCommandLog would be orphaned (not cascade-deleted).
    """
    from members.models import Device, DeviceUserMapping, GymProfileSettings
    from members.utils.scheduled_blocks import cancel_scheduled_blocks

    cancel_scheduled_blocks(member, reason=detail or 'member removed from software')
    gym = GymProfileSettings.load()
    pin = _member_pin(member)
    if not (gym.allow_push_fingerprint and gym.auto_remove_on_member_delete and pin):
        return None

    if record_log:
        return queue_device_command(
            member,
            action=DeviceCommandLog.ACTION_DELETE,
            requested_by=requested_by,
            detail=detail or f'auto: member removed from software (PIN {pin})',
        )

    # pre_delete / collector-safe path: no DeviceCommandLog row.
    DeviceUserMapping.objects.filter(member=member, is_active=True).update(is_active=False)
    clear_pin_local_state(pin)
    if device_commands_live():
        body = _delete_cmd_body(pin)
        for device in Device.objects.filter(is_active=True):
            queue_raw_command(device, body, None)
    return None


def queue_device_command(
    member: Member,
    *,
    action: str,
    requested_by=None,
    detail: str = '',
    include_userpic: bool = True,
) -> DeviceCommandLog:
    """
    Apply software-layer device state, write a DeviceCommandLog, and (when
    DEVICE_COMMANDS_LIVE=True) queue the ADMS wire command to DeviceCommandQueue
    so the device picks it up on its next getrequest poll.

    Supported actions: BLOCK, UNBLOCK, ENROLL, DELETE

    include_userpic: when False, skip Cloudinary download + USERPIC queue
    (sale hot path — portrait is cosmetic; face unlock uses BIODATA).
    """
    from members.utils.device_mapping import ensure_member_device_mapping

    pin = _member_pin(member)
    live = device_commands_live()
    push_access = False
    include_biodata = True
    cmd_body = ''

    if action == DeviceCommandLog.ACTION_BLOCK:
        member.is_device_blocked = True
        member.save(update_fields=['is_device_blocked'])
        # ZAM180-NF ignores Expires/EndDatetime. Only DATA DELETE USERINFO refuses the door.
        # Keep DeviceBioTemplate so Restore can put the face back without a re-scan.
        cmd_body = _delete_cmd_body(pin) if pin else ''
        from members.models import DevicePinUser
        if pin:
            DevicePinUser.objects.filter(pin=pin).delete()
        default_detail = (
            f'Queued live BLOCK — removed from readers ({cmd_body[:60]}). Saved face kept for restore.'
            if live else 'Software block only (DEVICE_COMMANDS_LIVE off)'
        )

    elif action == DeviceCommandLog.ACTION_UNBLOCK:
        member.is_device_blocked = False
        member.save(update_fields=['is_device_blocked'])
        push_access = bool(pin)
        include_biodata = True
        has_face = bool(pin and _biodata_cmd_bodies(pin))
        if live and pin:
            default_detail = (
                f'Queued live UNBLOCK — name + saved face restored on readers (PIN={pin}).'
                if has_face else
                f'Queued live UNBLOCK — name restored on readers (PIN={pin}). No saved face; member must scan once.'
            )
        else:
            default_detail = 'Software unblock only (DEVICE_COMMANDS_LIVE off)'

    elif action == DeviceCommandLog.ACTION_ENROLL:
        mapping = ensure_member_device_mapping(
            member,
            source=DeviceUserMapping.SOURCE_MANUAL_LINK,
            user=requested_by,
            activate=True,
        )
        if mapping is None:
            raise ValueError(
                'Cannot enroll: set Client ID / Door PIN (10-digit mobile) on the member profile first.'
            )
        pin = mapping.device_user_id or pin
        push_access = bool(pin)
        include_biodata = True
        default_detail = 'Queued live ENROLL to device' if live else 'Software mapping only (DEVICE_COMMANDS_LIVE off)'

    elif action == DeviceCommandLog.ACTION_DELETE:
        # Soft-deactivate any active mapping for this member
        DeviceUserMapping.objects.filter(member=member, is_active=True).update(is_active=False)
        cmd_body = _delete_cmd_body(pin) if pin else ''
        if pin:
            clear_pin_local_state(pin)
        default_detail = 'Queued live DELETE to device' if live else 'Software mapping deactivated (DEVICE_COMMANDS_LIVE off)'

    else:
        raise ValueError(f'Unsupported device action: {action}')

    status = DeviceCommandLog.STATUS_QUEUED if live else DeviceCommandLog.STATUS_DRY_RUN
    log = DeviceCommandLog.objects.create(
        member=member,
        action=action,
        status=status,
        device_user_id=pin or '',
        detail=detail or default_detail,
        requested_by=requested_by,
    )

    if live and pin:
        if push_access:
            push_member_access(pin, member.name, log, include_biodata=include_biodata)
            # Profile portrait for the verify-screen circle (Display User Photo must be ON).
            # Sale path passes include_userpic=False so Cloudinary I/O does not block Save.
            if include_userpic:
                try:
                    push_member_userpic(member, log)
                except Exception:
                    pass
        elif cmd_body:
            _push_to_all_devices(cmd_body, log)

    return log


def _membership_allows_door_access(membership) -> bool:
    """True when this period should currently admit the member (not frozen/expired/transferred)."""
    from members.models import MemberMembership

    if membership is None:
        return False
    if getattr(membership, 'transferred_to_id', None):
        return False
    if getattr(membership, 'is_suspended', False):
        return False
    try:
        membership.refresh_status(save=True)
    except Exception:
        pass
    status = getattr(membership, 'status', None) or ''
    # ACTIVE covers current and not-yet-started periods (refresh_status only
    # expires after end_date). Firmware does not enforce soft start dates.
    if status == MemberMembership.STATUS_ACTIVE:
        return True
    member = getattr(membership, 'member', None)
    if member is None:
        return False
    from members.utils.combined_programme import member_has_active_programme
    return member_has_active_programme(member)


def sync_member_reader_after_sale(
    member: Member,
    *,
    membership=None,
    payment=None,
    requested_by=None,
    detail: str = '',
    enroll_mode: str = 'renewal',
    include_userpic: bool = True,
    schedule_blocks: bool = True,
) -> DeviceCommandLog | None:
    """
    After a new-member / resale invoice: schedule expiry & payment-due blocks, then
    push the member to the readers immediately (no wait for manual Push to reader).

    enroll_mode:
      - 'new'      → respects auto_enroll_new_members
      - 'renewal'  → respects auto_enroll_on_renewal (also used for upgrade/resale)
      - 'transfer' → respects auto_enroll_on_transfer

    include_userpic: False on sale outbox path (no Cloudinary wait).
    schedule_blocks: False when blocks were already written with the outbox row.
    """
    from members.models import DeviceCommandLog, GymProfileSettings, MemberMembership
    from members.utils.scheduled_blocks import (
        member_has_overdue_payment_due,
        schedule_block_for_membership,
        sync_payment_due_device_access,
    )

    gym = GymProfileSettings.load()

    period = membership
    if period is None:
        period = (
            MemberMembership.all_objects.filter(member=member)
            .order_by('-start_date', '-pk')
            .first()
        )
    if schedule_blocks:
        if period is not None:
            try:
                schedule_block_for_membership(period)
            except Exception:
                pass

        if payment is not None:
            try:
                sync_payment_due_device_access(payment, requested_by=requested_by)
            except Exception:
                pass

    if not gym.allow_push_fingerprint:
        return None

    flag_ok = {
        'new': bool(gym.auto_enroll_new_members),
        'renewal': bool(gym.auto_enroll_on_renewal),
        'transfer': bool(gym.auto_enroll_on_transfer),
    }.get(enroll_mode, bool(gym.auto_enroll_on_renewal))
    if not flag_ok:
        return None

    pin = _member_pin(member)
    if not pin:
        return None

    member.refresh_from_db()
    if member_has_overdue_payment_due(member):
        return None
    if not _membership_allows_door_access(period):
        return None

    # Prefer UNBLOCK when software says blocked (clears flag + restores face).
    # Otherwise ENROLL so USERINFO (+ saved face) is pushed without waiting for
    # Biometric → Push to reader.
    action = (
        DeviceCommandLog.ACTION_UNBLOCK
        if member.is_device_blocked
        else DeviceCommandLog.ACTION_ENROLL
    )
    return queue_device_command(
        member,
        action=action,
        requested_by=requested_by,
        detail=detail or f'auto: {enroll_mode} sale — push to reader',
        include_userpic=include_userpic,
    )


_PENDING_SYNC_MAX_ATTEMPTS = 10


def _running_tests() -> bool:
    import os
    import sys

    if os.environ.get('DJANGO_TEST', '').strip().lower() in ('1', 'true', 'yes', 'on'):
        return True
    return any(arg == 'test' or arg.endswith('test') for arg in sys.argv)


def _sale_sync_schedule_blocks(pending) -> None:
    """Cheap expiry / payment-due schedules (same txn as sale when possible)."""
    from members.models import MemberMembership, PaymentHistory
    from members.utils.scheduled_blocks import (
        schedule_block_for_membership,
        sync_payment_due_device_access,
    )

    period = None
    if pending.membership_id:
        period = MemberMembership.all_objects.filter(pk=pending.membership_id).first()
    if period is None:
        period = (
            MemberMembership.all_objects.filter(member_id=pending.member_id)
            .order_by('-start_date', '-pk')
            .first()
        )
    if period is not None:
        try:
            schedule_block_for_membership(period)
        except Exception:
            pass

    payment = None
    if pending.payment_id:
        payment = PaymentHistory.all_objects.filter(pk=pending.payment_id).first()
    if payment is not None:
        try:
            sync_payment_due_device_access(payment, requested_by=pending.requested_by)
        except Exception:
            pass


def process_pending_sale_device_sync(pending_id: int) -> str:
    """
    Process one outbox row: ENROLL/UNBLOCK without USERPIC.
    Returns final status string (done / skipped / failed / pending).
    """
    from django.utils import timezone

    from members.models import MemberMembership, PaymentHistory, PendingSaleDeviceSync

    pending = PendingSaleDeviceSync.objects.filter(pk=pending_id).first()
    if pending is None:
        return 'missing'
    if pending.status != PendingSaleDeviceSync.STATUS_PENDING:
        return pending.status

    pending.attempts = int(pending.attempts or 0) + 1
    pending.save(update_fields=['attempts', 'updated_at'])

    try:
        member = pending.member
        membership = None
        if pending.membership_id:
            membership = MemberMembership.all_objects.filter(pk=pending.membership_id).first()
        payment = None
        if pending.payment_id:
            payment = PaymentHistory.all_objects.filter(pk=pending.payment_id).first()

        log = sync_member_reader_after_sale(
            member,
            membership=membership,
            payment=payment,
            requested_by=pending.requested_by,
            detail=pending.detail or f'auto: {pending.enroll_mode} sale — push to reader',
            enroll_mode=pending.enroll_mode,
            include_userpic=False,
            schedule_blocks=False,
        )
        pending.status = (
            PendingSaleDeviceSync.STATUS_DONE
            if log is not None
            else PendingSaleDeviceSync.STATUS_SKIPPED
        )
        pending.last_error = ''
        pending.processed_at = timezone.now()
        pending.save(update_fields=['status', 'last_error', 'processed_at', 'updated_at'])
        return pending.status
    except Exception as exc:
        pending.last_error = str(exc)[:2000]
        if pending.attempts >= _PENDING_SYNC_MAX_ATTEMPTS:
            pending.status = PendingSaleDeviceSync.STATUS_FAILED
            pending.processed_at = timezone.now()
            pending.save(update_fields=['status', 'last_error', 'processed_at', 'updated_at'])
            return PendingSaleDeviceSync.STATUS_FAILED
        pending.save(update_fields=['last_error', 'updated_at'])
        return PendingSaleDeviceSync.STATUS_PENDING


def process_pending_sale_device_syncs(*, limit: int = 50) -> dict:
    """Cron/relay: drain pending outbox rows (idempotent ENROLL)."""
    from members.models import PendingSaleDeviceSync

    ids = list(
        PendingSaleDeviceSync.objects.filter(status=PendingSaleDeviceSync.STATUS_PENDING)
        .order_by('created_at', 'pk')
        .values_list('pk', flat=True)[:limit]
    )
    counts = {'pending': 0, 'done': 0, 'skipped': 0, 'failed': 0, 'missing': 0}
    for pk in ids:
        status = process_pending_sale_device_sync(pk)
        counts[status] = counts.get(status, 0) + 1
    return {'processed': len(ids), **counts}


def schedule_reader_sync_after_sale(
    member: Member,
    *,
    membership=None,
    payment=None,
    requested_by=None,
    detail: str = '',
    enroll_mode: str = 'renewal',
):
    """
    Durable sale→reader sync: outbox row + cheap block schedules in the sale txn,
    then on_commit ENROLL/UNBLOCK without Cloudinary USERPIC.

    Prefer this from create / renew / upgrade. Not a daemon thread — outbox + cron
    guarantee the push is not lost.
    """
    from django.db import transaction

    from members.models import PendingSaleDeviceSync

    member_id = getattr(member, 'pk', None)
    if not member_id:
        return None

    pending = PendingSaleDeviceSync.objects.create(
        member=member,
        membership_id=getattr(membership, 'pk', None),
        payment_id=getattr(payment, 'pk', None),
        enroll_mode=enroll_mode or PendingSaleDeviceSync.ENROLL_RENEWAL,
        detail=(detail or '')[:255],
        requested_by=requested_by if getattr(requested_by, 'is_authenticated', False) else None,
        status=PendingSaleDeviceSync.STATUS_PENDING,
    )
    try:
        _sale_sync_schedule_blocks(pending)
    except Exception:
        pass

    pending_id = pending.pk

    def _run():
        process_pending_sale_device_sync(pending_id)

    # Tests: process immediately (TestCase never commits, so on_commit would not run).
    if _running_tests():
        _run()
        return pending

    if transaction.get_connection().in_atomic_block:
        transaction.on_commit(_run)
    else:
        _run()
    return pending
