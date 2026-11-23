"""Ingest ADMS punches: match PIN via DeviceUserMapping (fallback phone), store PunchLog."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any, Optional
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from members.models import AttendanceRecord, Member, MemberMembership, PunchLog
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


def find_member_by_pin(pin: str) -> Optional[Member]:
    """
    Resolve ATTLOG PIN to a Member.

    Prefer active DeviceUserMapping; fall back to Member.phone (E.164 / digits).
    """
    mapping = find_mapping_by_pin(pin)
    if mapping and mapping.member_id:
        return mapping.member

    for candidate in phone_lookup_candidates(pin):
        member = Member.objects.filter(phone=candidate).first()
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
    """True if member has a non-transferred membership covering on_date."""
    return MemberMembership.objects.filter(
        member=member,
        start_date__lte=on_date,
        end_date__gte=on_date,
        transferred_to__isnull=True,
    ).exists()


@transaction.atomic
def ingest_punch(
    *,
    pin: str,
    punched_at: Any,
    device_sn: str = '',
    status: int = 0,
    verify_type: int = 0,
    raw_line: str = '',
) -> dict[str, Any]:
    """
    Store a punch and mark Present when the PIN matches a mapped member.

    Idempotent on (device_sn, pin, punched_at). Also skips near-duplicate
    scans within DEDUP_SECONDS for the same device + PIN.
    """
    pin_s = str(pin or '').strip()
    if not pin_s:
        raise ValueError('pin is required')

    sn = str(device_sn or '').strip()[:64]
    when = parse_punched_at(punched_at)
    try:
        status_i = int(status)
    except (TypeError, ValueError):
        status_i = 0
    try:
        verify_i = int(verify_type)
    except (TypeError, ValueError):
        verify_i = 0

    if sn:
        upsert_device_from_sn(sn)

    existing = PunchLog.objects.filter(
        device_sn=sn,
        pin=pin_s,
        punched_at=when,
    ).first()
    if existing:
        return {
            'created': False,
            'duplicate': True,
            'punch_id': existing.pk,
            'member_id': existing.member_id,
            'mapped': existing.member_id is not None,
            'membership_active': None,
        }

    window_start = when - timedelta(seconds=DEDUP_SECONDS)
    near = (
        PunchLog.objects.filter(
            device_sn=sn,
            pin=pin_s,
            punched_at__gte=window_start,
            punched_at__lte=when,
        )
        .order_by('-punched_at')
        .first()
    )
    if near:
        return {
            'created': False,
            'duplicate': True,
            'punch_id': near.pk,
            'member_id': near.member_id,
            'mapped': near.member_id is not None,
            'membership_active': None,
            'dedup_window': True,
        }

    member = find_member_by_pin(pin_s)
    punch = PunchLog.objects.create(
        device_sn=sn,
        pin=pin_s,
        punched_at=when,
        status=status_i,
        verify_type=verify_i,
        member=member,
        raw_line=(raw_line or '')[:255],
    )

    membership_active = None
    if member:
        day = timezone.localtime(when, _app_tz()).date()
        membership_active = member_has_active_membership(member, day)
        AttendanceRecord.objects.update_or_create(
            member=member,
            date=day,
            defaults={
                'status': AttendanceRecord.STATUS_PRESENT,
                'marked_by': None,
                'notes': _attendance_note(when, verify_i, expired=not membership_active),
            },
        )
        if not membership_active:
            logger.info(
                'punch from inactive membership member_id=%s pin=%s',
                member.pk,
                pin_s,
            )

    return {
        'created': True,
        'duplicate': False,
        'punch_id': punch.pk,
        'member_id': member.pk if member else None,
        'mapped': member is not None,
        'membership_active': membership_active,
    }


def link_punch_to_member(punch: PunchLog, member: Member) -> PunchLog:
    """Map an unmapped punch to a member and mark that day Present."""
    punch.member = member
    punch.save(update_fields=['member'])
    day = timezone.localtime(punch.punched_at, _app_tz()).date()
    active = member_has_active_membership(member, day)
    AttendanceRecord.objects.update_or_create(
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
        },
    )
    return punch
