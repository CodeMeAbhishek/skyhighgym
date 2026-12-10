"""Rebuild AttendanceRecord Present rows from linked PunchLog (SSOT for hub / follow-up)."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Iterable

from django.db import transaction
from django.utils import timezone

from members.models import AttendanceRecord, MemberMembership, PunchLog
from members.utils.punch_ingest import _app_tz, _attendance_note


def _memberships_by_member(member_ids: Iterable[int]) -> dict[int, list]:
    out: dict[int, list] = defaultdict(list)
    for m in MemberMembership.all_objects.filter(member_id__in=list(member_ids)):
        out[m.member_id].append(m)
    return out


def _has_active_membership(member_id: int, day, memberships_by_member: dict) -> bool:
    for m in memberships_by_member.get(member_id, []):
        if (
            m.start_date <= day <= m.end_date
            and not m.transferred_to_id
            and not m.is_suspended
        ):
            return True
    return False


def sync_present_from_punches(
    *,
    days: int = 30,
    member_ids: Iterable[int] | None = None,
    active_only: bool = False,
) -> dict:
    """Ensure Present AttendanceRecord for each (member, local day) with a linked punch.

    Fast path: only **creates** missing Present days (bulk). Existing Present rows
    are left alone (already SSOT). Does not link unmapped punches.

    When ``active_only`` is True, only members with a covering membership *today*
    are included (Need follow-up / hub roster scope).
    """
    days = max(1, int(days))
    now = timezone.now()
    start = now - timedelta(days=days)
    today = timezone.localdate()
    window_start = today - timedelta(days=days)

    qs = PunchLog.all_objects.filter(punched_at__gte=start, member_id__isnull=False)
    if member_ids is not None:
        ids = list(member_ids)
        qs = qs.filter(member_id__in=ids)
    elif active_only:
        from members.attendance_views import active_members_for_date

        ids = list(active_members_for_date(today).values_list('pk', flat=True))
        qs = qs.filter(member_id__in=ids)
    else:
        ids = None

    punches = list(qs.only('pk', 'member_id', 'punched_at', 'verify_type', 'ingest_event_id'))
    if not punches:
        return {
            'days': days,
            'punch_count': 0,
            'member_day_count': 0,
            'created': 0,
            'updated': 0,
            'unchanged': 0,
        }

    app_tz = _app_tz()
    latest_by_key: dict[tuple[int, object], PunchLog] = {}
    for punch in punches:
        day = timezone.localtime(punch.punched_at, app_tz).date()
        key = (punch.member_id, day)
        if key not in latest_by_key or punch.punched_at > latest_by_key[key].punched_at:
            latest_by_key[key] = punch

    mid_list = list({mid for mid, _ in latest_by_key})
    existing = set(
        AttendanceRecord.all_objects.filter(
            member_id__in=mid_list,
            date__gte=window_start,
            date__lte=today,
            status=AttendanceRecord.STATUS_PRESENT,
        ).values_list('member_id', 'date')
    )

    missing = {
        key: punch for key, punch in latest_by_key.items() if key not in existing
    }
    unchanged = len(latest_by_key) - len(missing)
    if not missing:
        return {
            'days': days,
            'punch_count': len(punches),
            'member_day_count': len(latest_by_key),
            'created': 0,
            'updated': 0,
            'unchanged': unchanged,
        }

    memberships_by_member = _memberships_by_member({mid for mid, _ in missing})
    to_create = []
    for (member_id, day), punch in missing.items():
        active = _has_active_membership(member_id, day, memberships_by_member)
        to_create.append(
            AttendanceRecord(
                member_id=member_id,
                date=day,
                status=AttendanceRecord.STATUS_PRESENT,
                marked_by=None,
                notes=_attendance_note(
                    punch.punched_at, punch.verify_type, expired=not active
                ),
                ingest_event_id=punch.ingest_event_id,
            )
        )

    created = 0
    batch_size = 200
    for i in range(0, len(to_create), batch_size):
        chunk = to_create[i : i + batch_size]
        with transaction.atomic():
            AttendanceRecord.all_objects.bulk_create(chunk, ignore_conflicts=True)
        created += len(chunk)

    return {
        'days': days,
        'punch_count': len(punches),
        'member_day_count': len(latest_by_key),
        'created': created,
        'updated': 0,
        'unchanged': unchanged,
    }
