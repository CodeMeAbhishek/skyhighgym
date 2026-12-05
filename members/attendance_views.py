"""
Attendance hub + live punch feed + ranked leaders (streak / most present).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from members.enhanced_permissions import has_model_permission
from members.models import AttendanceRecord, Member
from members.utils.attendance_calendar import current_present_streak, max_present_streak


def _can_view_attendance(user):
    return has_model_permission(user, 'AttendanceRecord', 'view')


def _can_mark_attendance(user):
    return (
        has_model_permission(user, 'AttendanceRecord', 'mark')
        or has_model_permission(user, 'AttendanceRecord', 'change')
        or has_model_permission(user, 'Member', 'change')
    )


def _can_export_attendance(user):
    from members.utils.owner_export import is_gym_owner_exporter

    return is_gym_owner_exporter(user)


def _parse_date(raw, default=None):
    if not raw:
        return default or timezone.now().date()
    try:
        return datetime.strptime(str(raw).strip(), '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return default or timezone.now().date()


def active_members_for_date(attendance_date):
    """Members with a non-transferred membership covering the given date."""
    return (
        Member.objects.filter(
            memberships__start_date__lte=attendance_date,
            memberships__end_date__gte=attendance_date,
            memberships__transferred_to__isnull=True,
        )
        .distinct()
        .order_by('name', 'reg_no')
    )


def _unmapped_punch_count():
    from members.models import PunchLog

    return PunchLog.objects.filter(member__isnull=True).count()


def _day_punch_stats(attendance_date):
    from members.models import AttendanceIngestEvent, PunchLog

    day_start = timezone.make_aware(datetime.combine(attendance_date, datetime.min.time()))
    day_end = timezone.make_aware(datetime.combine(attendance_date, datetime.max.time()))
    punches = PunchLog.objects.filter(punched_at__gte=day_start, punched_at__lte=day_end)
    punch_count = punches.count()
    mapped_count = punches.filter(member__isnull=False).count()
    unmapped_ingest = AttendanceIngestEvent.objects.filter(
        occurred_at_device__gte=day_start,
        occurred_at_device__lte=day_end,
        match_state=AttendanceIngestEvent.MATCH_UNMAPPED,
    ).count()
    return {
        'punch_count': punch_count,
        'mapped_count': mapped_count,
        'feed_unmapped_count': punch_count - mapped_count,
        'day_unmapped_ingest_count': unmapped_ingest,
    }


def _roster_day_counts(attendance_date):
    members_qs = active_members_for_date(attendance_date)
    member_ids = list(members_qs.values_list('pk', flat=True))
    day_records = {
        r.member_id: r.status
        for r in AttendanceRecord.objects.filter(date=attendance_date, member_id__in=member_ids)
    }
    present = absent = unmarked = 0
    for mid in member_ids:
        status = day_records.get(mid, '')
        if status == AttendanceRecord.STATUS_PRESENT:
            present += 1
        elif status == AttendanceRecord.STATUS_ABSENT:
            absent += 1
        else:
            unmarked += 1
    return {
        'total_active': len(member_ids),
        'present_count': present,
        'absent_count': absent,
        'unmarked_count': unmarked,
    }


def attendance_followup_stats(as_of=None, days=None):
    """Active members with no Present mark within Configuration follow-up days.

    Matches GymOWl Attendance Followup: flag after N days without a check-in.
    Members who never marked present also count.
    """
    from django.db.models import Max

    from members.models import GymProfileSettings

    today = as_of or timezone.localdate()
    if days is None:
        days = max(1, int(GymProfileSettings.load().attendance_followup_days or 7))
    else:
        days = max(1, int(days))
    cutoff = today - timedelta(days=days)
    active_ids = list(active_members_for_date(today).values_list('pk', flat=True))
    if not active_ids:
        return {'followup_days': days, 'followup_needed_count': 0, 'followup_cutoff': cutoff}

    last_present = {
        row['member_id']: row['last']
        for row in AttendanceRecord.objects.filter(
            member_id__in=active_ids,
            status=AttendanceRecord.STATUS_PRESENT,
        )
        .values('member_id')
        .annotate(last=Max('date'))
    }
    needed = 0
    for mid in active_ids:
        last = last_present.get(mid)
        if last is None or last < cutoff:
            needed += 1
    return {
        'followup_days': days,
        'followup_needed_count': needed,
        'followup_cutoff': cutoff,
    }


@login_required
@require_GET
def attendance_hub(request):
    """Attendance overview — today’s KPIs plus feed / present / leaders snapshots."""
    if not _can_view_attendance(request.user):
        raise PermissionDenied('You do not have permission to view attendance.')

    from members.models import PunchLog
    from members.utils.punch_ingest import verify_label

    today = timezone.localdate()
    punch_stats = _day_punch_stats(today)
    roster = _roster_day_counts(today)

    day_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    day_end = timezone.make_aware(datetime.combine(today, datetime.max.time()))
    recent_punches = list(
        PunchLog.objects.filter(punched_at__gte=day_start, punched_at__lte=day_end)
        .select_related('member')
        .order_by('-punched_at', '-pk')[:10]
    )
    from members.utils.punch_display import enrich_punches_for_display
    for punch in recent_punches:
        punch.verify_label = verify_label(punch.verify_type)
    enrich_punches_for_display(recent_punches)

    present_members = list(
        Member.objects.filter(
            pk__in=AttendanceRecord.objects.filter(
                date=today,
                status=AttendanceRecord.STATUS_PRESENT,
                member_id__in=active_members_for_date(today).values_list('pk', flat=True),
            ).values_list('member_id', flat=True)
        ).order_by('name', 'reg_no')[:24]
    )

    # Compact top streaks for overview (same 30-day window as Leaders)
    streak_days = 30
    streak_start = today - timedelta(days=streak_days - 1)
    active_ids = list(active_members_for_date(today).values_list('pk', flat=True))
    present_by_member: dict[int, set] = defaultdict(set)
    if active_ids:
        for mid, d in AttendanceRecord.objects.filter(
            member_id__in=active_ids,
            date__gte=streak_start,
            date__lte=today,
            status=AttendanceRecord.STATUS_PRESENT,
        ).values_list('member_id', 'date'):
            present_by_member[mid].add(d)

    streak_rows = []
    member_by_id = {
        m.pk: m
        for m in Member.objects.filter(pk__in=active_ids).only('pk', 'name', 'reg_no')
    }
    for mid, dates in present_by_member.items():
        member = member_by_id.get(mid)
        if not member:
            continue
        cur = current_present_streak(dates, today)
        if cur <= 0:
            continue
        streak_rows.append(
            {
                'member': member,
                'current_streak': cur,
                'max_streak': max_present_streak(dates),
                'present_in_window': len(dates),
            }
        )
    streak_rows.sort(key=lambda r: (-r['current_streak'], -r['max_streak'], -r['present_in_window']))
    top_streaks = streak_rows[:5]
    followup = attendance_followup_stats(as_of=today)

    return render(
        request,
        'members/attendance_hub.html',
        {
            'attendance_date': today,
            'is_today': True,
            'unmapped_punch_count': _unmapped_punch_count(),
            'attendance_tab': 'hub',
            'recent_punches': recent_punches,
            'present_members': present_members,
            'present_more_count': max(0, roster['present_count'] - len(present_members)),
            'top_streaks': top_streaks,
            'streak_days': streak_days,
            **punch_stats,
            **roster,
            **followup,
        },
    )


@login_required
@require_GET
def attendance_desk(request):
    """Live biometric punch feed (newest first)."""
    if not _can_view_attendance(request.user):
        raise PermissionDenied('You do not have permission to view attendance.')

    from members.models import PunchLog
    from members.utils.punch_ingest import verify_label

    attendance_date = _parse_date(request.GET.get('date'))
    is_today = attendance_date == timezone.localdate()
    day_start = timezone.make_aware(datetime.combine(attendance_date, datetime.min.time()))
    day_end = timezone.make_aware(datetime.combine(attendance_date, datetime.max.time()))

    from members.utils.gym_config import gym_config_allows

    member_search_q = (request.GET.get('search') or '').strip()
    if member_search_q and not gym_config_allows(request.user, 'allow_member_search_in_attendance'):
        member_search_q = ''
    punch_qs = PunchLog.objects.filter(punched_at__gte=day_start, punched_at__lte=day_end).select_related('member')
    if member_search_q:
        from django.db.models import Q
        from members.models import Employee
        from members.utils.phone import terminal_pin as _terminal_pin

        staff_pins = []
        for emp in Employee.objects.filter(
            Q(name__icontains=member_search_q) | Q(phone__icontains=member_search_q)
        ).exclude(phone='').only('phone'):
            try:
                pin = _terminal_pin(emp.phone)
            except ValueError:
                pin = None
            if pin:
                staff_pins.append(pin)

        punch_qs = punch_qs.filter(
            Q(member__name__icontains=member_search_q)
            | Q(member__phone__icontains=member_search_q)
            | Q(member__reg_no__icontains=member_search_q)
            | Q(pin__icontains=member_search_q)
            | Q(pin__in=staff_pins)
        )
    day_punches = list(punch_qs.order_by('-punched_at', '-pk')[:80])

    # Build sn → device label map (e.g. "Main Entrance · P")
    from members.models import Device as _Device
    from members.utils.punch_display import enrich_punches_for_display
    _device_map = {
        d.serial_number: d
        for d in _Device.objects.filter(is_active=True)
    }

    for punch in day_punches:
        punch.verify_label = verify_label(punch.verify_type)
        dev = _device_map.get(punch.device_sn or '')
        if dev:
            role = dev.device_type or ''
            short_name = (dev.name or dev.serial_number or '').split('(')[0].strip()
            punch.device_label = short_name
            punch.device_role = role   # 'P', 'S', etc.
        else:
            punch.device_label = punch.device_sn or '—'
            punch.device_role = ''
    enrich_punches_for_display(day_punches)

    stats = _day_punch_stats(attendance_date)

    return render(
        request,
        'members/attendance_live.html',
        {
            'attendance_date': attendance_date,
            'is_today': is_today,
            'day_punches': day_punches,
            'mapped_count': stats['mapped_count'],
            'feed_unmapped_count': stats['feed_unmapped_count'],
            'day_unmapped_ingest_count': stats['day_unmapped_ingest_count'],
            'unmapped_punch_count': _unmapped_punch_count(),
            'attendance_tab': 'live',
            'member_search_q': member_search_q,
        },
    )


@login_required
@require_GET
def attendance_leaders(request):
    """Ranked members by current streak or most days present."""
    if not _can_view_attendance(request.user):
        raise PermissionDenied('You do not have permission to view attendance.')

    search = (request.GET.get('search') or '').strip()
    sort = (request.GET.get('sort') or 'streak').strip().lower()
    if sort not in ('streak', 'present'):
        sort = 'streak'

    today = timezone.localdate()
    streak_days = 30
    streak_start = today - timedelta(days=streak_days - 1)

    members_qs = active_members_for_date(today)
    if search:
        members_qs = members_qs.filter(
            Q(name__icontains=search)
            | Q(reg_no__icontains=search)
            | Q(phone__icontains=search)
        )

    member_list = list(members_qs)
    member_ids = [m.pk for m in member_list]

    day_status = {
        r.member_id: r.status
        for r in AttendanceRecord.objects.filter(date=today, member_id__in=member_ids)
    }

    present_by_member: dict[int, set] = defaultdict(set)
    if member_ids:
        for mid, d in AttendanceRecord.objects.filter(
            member_id__in=member_ids,
            date__gte=streak_start,
            date__lte=today,
            status=AttendanceRecord.STATUS_PRESENT,
        ).values_list('member_id', 'date'):
            present_by_member[mid].add(d)

    rows = []
    for member in member_list:
        present_dates = present_by_member.get(member.pk, set())
        cur_streak = current_present_streak(present_dates, today)
        best_streak = max_present_streak(present_dates)
        present_in_window = len(present_dates)
        rows.append(
            {
                'member': member,
                'status': day_status.get(member.pk, ''),
                'current_streak': cur_streak,
                'max_streak': best_streak,
                'present_in_window': present_in_window,
                'streak_pct': int(round(100 * present_in_window / streak_days)) if streak_days else 0,
            }
        )

    if sort == 'present':
        rows.sort(
            key=lambda r: (
                -r['present_in_window'],
                -r['current_streak'],
                -r['max_streak'],
                (r['member'].name or '').lower(),
            )
        )
        metric_label = f'Most present ({streak_days} days)'
    else:
        rows.sort(
            key=lambda r: (
                -r['current_streak'],
                -r['max_streak'],
                -r['present_in_window'],
                (r['member'].name or '').lower(),
            )
        )
        metric_label = 'Longest current streak'

    # Rank after sort (ties share next ordinal by position)
    for i, row in enumerate(rows, start=1):
        row['rank'] = i

    podium = rows[:3]
    paginator = Paginator(rows, 40)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'members/attendance_leaders.html',
        {
            'attendance_date': today,
            'search': search,
            'sort': sort,
            'metric_label': metric_label,
            'page_obj': page_obj,
            'podium': podium,
            'total_ranked': len(rows),
            'streak_days': streak_days,
            'unmapped_punch_count': _unmapped_punch_count(),
            'attendance_tab': 'leaders',
            'is_today': True,
        },
    )


@login_required
@require_GET
def attendance_streaks_redirect(request):
    """Old streaks URL → leaders."""
    qs = request.META.get('QUERY_STRING')
    target = '/members/attendance/leaders/'
    if qs:
        target = f'{target}?{qs}'
    return redirect(target)


@login_required
@require_POST
def attendance_mark(request):
    """Manual marking disabled — attendance is biometric-only."""
    return JsonResponse(
        {
            'ok': False,
            'message': 'Manual Present/Absent is disabled. Attendance comes from eSSL punches.',
        },
        status=403,
    )


@login_required
@require_GET
def attendance_clear(request):
    """Manual clear disabled — attendance is biometric-only."""
    messages.error(request, 'Manual attendance clear is disabled. Status comes from eSSL punches.')
    return redirect('members:attendance_leaders')
