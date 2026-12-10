"""Ingest ADMS punches: append AttendanceIngestEvent, project PunchLog, mark Present."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from members.models import (
    AttendanceIngestEvent,
    AttendanceRecord,
    Member,
    MemberMembership,
    PunchLog,
)
from members.utils.device_mapping import find_mapping_by_pin, upsert_device_from_sn
from members.utils.phone import phone_lookup_candidates

logger = logging.getLogger(__name__)

# Ignore repeat scans within this window (anti buddy-punch / double face scan).
DEDUP_SECONDS = 60

_VERIFY_LABELS = {
    0: 'password',
    1: 'fingerprint',
    4: 'card',
    15: 'face',
    20: 'face+fp',
}


def _app_tz():
    name = getattr(settings, 'TIME_ZONE', 'Asia/Kolkata') or 'Asia/Kolkata'
    try:
        return ZoneInfo(name)
    except Exception:
        return ZoneInfo('Asia/Kolkata')


def parse_punched_at(raw: Any) -> datetime:
    """Parse punch timestamp; assume app timezone when naive."""
    if isinstance(raw, datetime):
        dt = raw
    else:
        text = str(raw or '').strip()
        if not text:
            raise ValueError('punched_at is required')
        # ATTLOG often uses "YYYY-MM-DD HH:MM:SS"
        dt = parse_datetime(text.replace(' ', 'T', 1) if ' ' in text and 'T' not in text else text)
        if dt is None:
            try:
                dt = datetime.strptime(text, '%Y-%m-%d %H:%M:%S')
            except ValueError as exc:
                raise ValueError(f'Invalid punched_at: {text}') from exc
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt, _app_tz())
    return dt


def compute_raw_event_hash(
    *,
    device_sn: str,
    pin: str,
    punched_at: datetime,
    status: int,
    verify_type: int,
) -> str:
    """Stable SHA-256 for exact punch identity (device + PIN + time + status + verify)."""
    payload = '|'.join(
        [
            (device_sn or '').strip(),
            (pin or '').strip(),
            punched_at.isoformat(),
            str(int(status)),
            str(int(verify_type)),
        ]
    )
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def find_member_by_pin(pin: str) -> Optional[Member]:
    """
    Resolve ATTLOG PIN to a Member.

    Reader User ID / PIN is Member.client_id (unique door identity). Order:
    1. Active DeviceUserMapping
    2. Member.client_id (exact PIN / digit candidates)
    3. Member.phone (E.164 / digits) as legacy fallback
    """
    mapping = find_mapping_by_pin(pin)
    if mapping and mapping.member_id:
        return mapping.member

    for candidate in phone_lookup_candidates(pin):
        member = Member.all_objects.filter(client_id=candidate).first()
        if member:
            return member

    for candidate in phone_lookup_candidates(pin):
        member = Member.all_objects.filter(phone=candidate).first()
        if member:
            return member
    return None


def verify_label(verify_type: int) -> str:
    return _VERIFY_LABELS.get(int(verify_type or 0), f'verify={verify_type}')


def _attendance_note(punched_at: datetime, verify_type: int, *, expired: bool = False) -> str:
    local = timezone.localtime(punched_at, _app_tz())
    note = f'punch {local.strftime("%H:%M")} {verify_label(verify_type)}'
    if expired:
        note = f'{note} (membership inactive)'
    return note[:255]


def member_has_active_membership(member: Member, on_date) -> bool:
    """True if a membership covers on_date by calendar (Active Membership sense).

    Date range, not transferred, not frozen. Freeze pauses entry; punches may
    still log with an inactive note.

    Door block (`Member.is_device_blocked`) is separate — do not fold it in here,
    or the profile shows “No active membership today” while an Active row exists.
    Readers / Unblock UI own door access badges.
    """
    return MemberMembership.all_objects.filter(
        member=member,
        start_date__lte=on_date,
        end_date__gte=on_date,
        transferred_to__isnull=True,
        is_suspended=False,
    ).exists()


def member_has_frozen_membership(member: Member, on_date) -> bool:
    """True if a covering membership is frozen on on_date (entry paused)."""
    return MemberMembership.all_objects.filter(
        member=member,
        start_date__lte=on_date,
        end_date__gte=on_date,
        transferred_to__isnull=True,
        is_suspended=True,
    ).exists()


def member_should_skip_expiry_block(member: Member, on_date, *, grace_days: int = 0) -> bool:
    """True if auto expiry-block must not run for this member.

    Looks at *any* non-transferred membership whose end_date is still within the
    grace window — not merely the row with the newest start_date / highest pk.
    Same-start sibling packages (active long term + expired short term) used to
    make the sweep pick the expired pk and wrongly BLOCK door access.
    """
    from datetime import timedelta

    cutoff = on_date - timedelta(days=int(grace_days or 0))
    return MemberMembership.all_objects.filter(
        member=member,
        transferred_to__isnull=True,
        end_date__gte=cutoff,
    ).exists()


def _duplicate_result(punch: PunchLog | None, *, dedup_window: bool = False) -> dict[str, Any]:
    return {
        'created': False,
        'duplicate': True,
        'punch_id': punch.pk if punch else None,
        'ingest_event_id': (
            punch.ingest_event_id if punch and punch.ingest_event_id else None
        ),
        'member_id': punch.member_id if punch else None,
        'mapped': bool(punch and punch.member_id),
        'membership_active': None,
        'dedup_window': dedup_window,
    }


@transaction.atomic
def ingest_punch(
    *,
    pin: str,
    punched_at: Any,
    device_sn: str = '',
    status: int = 0,
    verify_type: int = 0,
    raw_line: str = '',
    source_event_id: str = '',
) -> dict[str, Any]:
    """
    Append an AttendanceIngestEvent, project PunchLog, mark Present when mapped.

    Idempotent on:
    - source_event_id (upstream idempotency key) when provided
    - raw_event_hash of (device_sn, pin, punched_at, status, verify_type)
    - existing PunchLog (device_sn, pin, punched_at)
    - near-duplicate scans within DEDUP_SECONDS for the same device + PIN
    """
    pin_s = str(pin or '').strip()
    if not pin_s:
        raise ValueError('pin is required')

    sn = str(device_sn or '').strip()[:64]
    when = parse_punched_at(punched_at)
    source_id = str(source_event_id or '').strip()[:64]
    try:
        status_i = int(status)
    except (TypeError, ValueError):
        status_i = 0
    try:
        verify_i = int(verify_type)
    except (TypeError, ValueError):
        verify_i = 0

    device = upsert_device_from_sn(sn) if sn else None
    event_hash = compute_raw_event_hash(
        device_sn=sn,
        pin=pin_s,
        punched_at=when,
        status=status_i,
        verify_type=verify_i,
    )

    if source_id:
        existing_by_source = (
            AttendanceIngestEvent.objects.filter(source_event_id=source_id)
            .select_related('punch_log')
            .first()
        )
        if existing_by_source:
            punch = getattr(existing_by_source, 'punch_log', None)
            if punch is None:
                punch = PunchLog.all_objects.filter(source_event_id=source_id).first()
            return _duplicate_result(punch)

    existing_by_hash = (
        AttendanceIngestEvent.objects.filter(raw_event_hash=event_hash)
        .select_related('punch_log')
        .first()
    )
    if existing_by_hash:
        punch = getattr(existing_by_hash, 'punch_log', None)
        if punch is None:
            punch = PunchLog.all_objects.filter(
                device_sn=sn, pin=pin_s, punched_at=when
            ).first()
        return _duplicate_result(punch)

    existing = PunchLog.all_objects.filter(
        device_sn=sn,
        pin=pin_s,
        punched_at=when,
    ).first()
    if existing:
        return _duplicate_result(existing)

    window_start = when - timedelta(seconds=DEDUP_SECONDS)
    near = (
        PunchLog.all_objects.filter(
            device_sn=sn,
            pin=pin_s,
            punched_at__gte=window_start,
            punched_at__lte=when,
        )
        .order_by('-punched_at')
        .first()
    )
    if near:
        return _duplicate_result(near, dedup_window=True)

    member = find_member_by_pin(pin_s)
    match_state = (
        AttendanceIngestEvent.MATCH_MAPPED
        if member
        else AttendanceIngestEvent.MATCH_UNMAPPED
    )

    try:
        ingest_event = AttendanceIngestEvent.objects.create(
            device=device,
            device_sn=sn,
            device_user_id=pin_s,
            occurred_at_device=when,
            event_kind=AttendanceIngestEvent.EVENT_PUNCH,
            verify_type=verify_i,
            status=status_i,
            raw_event_hash=event_hash,
            source_event_id=source_id,
            raw_line=(raw_line or '')[:255],
            match_state=match_state,
            member=member,
        )
    except IntegrityError:
        # Race: another worker inserted the same hash / source id.
        raced = AttendanceIngestEvent.objects.filter(raw_event_hash=event_hash).first()
        if source_id and raced is None:
            raced = AttendanceIngestEvent.objects.filter(source_event_id=source_id).first()
        punch = None
        if raced:
            punch = getattr(raced, 'punch_log', None) or PunchLog.all_objects.filter(
                device_sn=sn, pin=pin_s, punched_at=when
            ).first()
        return _duplicate_result(punch)

    punch = PunchLog.all_objects.create(
        device_sn=sn,
        pin=pin_s,
        punched_at=when,
        status=status_i,
        verify_type=verify_i,
        member=member,
        raw_line=(raw_line or '')[:255],
        source_event_id=source_id,
        ingest_event=ingest_event,
    )

    membership_active = None
    if member:
        day = timezone.localtime(when, _app_tz()).date()
        membership_active = member_has_active_membership(member, day)
        AttendanceRecord.all_objects.update_or_create(
            member=member,
            date=day,
            defaults={
                'status': AttendanceRecord.STATUS_PRESENT,
                'marked_by': None,
                'notes': _attendance_note(when, verify_i, expired=not membership_active),
                'ingest_event': ingest_event,
            },
        )
        if not membership_active:
            logger.info(
                'punch from inactive membership member_id=%s pin=%s',
                member.pk,
                pin_s,
            )
            # Real-time block: expired member just punched — disable device access immediately
            if not member.is_device_blocked and member.terminal_pin:
                try:
                    from members.models import DeviceCommandLog, GymProfileSettings
                    from members.utils.device_access import queue_device_command
                    _gym = GymProfileSettings.load()
                    if _gym.allow_push_fingerprint and _gym.auto_block_on_expiry:
                        queue_device_command(
                            member,
                            action=DeviceCommandLog.ACTION_BLOCK,
                            requested_by=None,
                            detail='auto: expired member punched — blocked at entry',
                        )
                except Exception:
                    pass  # Never break punch recording on device errors

    return {
        'created': True,
        'duplicate': False,
        'punch_id': punch.pk,
        'ingest_event_id': ingest_event.pk,
        'member_id': member.pk if member else None,
        'mapped': member is not None,
        'membership_active': membership_active,
    }


def link_punch_to_member(punch: PunchLog, member: Member) -> PunchLog:
    """Map an unmapped punch to a member and mark that day Present."""
    punch.member = member
    punch.save(update_fields=['member'])
    if punch.ingest_event_id:
        AttendanceIngestEvent.objects.filter(pk=punch.ingest_event_id).update(
            member=member,
            match_state=AttendanceIngestEvent.MATCH_MAPPED,
        )
    day = timezone.localtime(punch.punched_at, _app_tz()).date()
    active = member_has_active_membership(member, day)
    AttendanceRecord.all_objects.update_or_create(
        member=member,
        date=day,
        defaults={
            'status': AttendanceRecord.STATUS_PRESENT,
            'marked_by': None,
            'notes': _attendance_note(
                punch.punched_at,
                punch.verify_type,
                expired=not active,
            ),
            'ingest_event': punch.ingest_event,
        },
    )
    return punch
