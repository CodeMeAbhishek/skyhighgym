"""
Daily Present / Absent attendance for members (no check-in/out times).
"""

from __future__ import annotations

from datetime import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from members.enhanced_permissions import has_model_permission
from members.models import AttendanceRecord, Member


def _can_view_attendance(user):
    return (
        has_model_permission(user, 'AttendanceRecord', 'view')
        or has_model_permission(user, 'Member', 'view')
    )


def _can_mark_attendance(user):
    return (
        has_model_permission(user, 'AttendanceRecord', 'mark')
        or has_model_permission(user, 'AttendanceRecord', 'change')
        or has_model_permission(user, 'Member', 'change')
    )


def _can_export_attendance(user):
    return (
        has_model_permission(user, 'AttendanceRecord', 'export')
        or has_model_permission(user, 'Member', 'export')
    )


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


@login_required
@require_GET
def attendance_desk(request):
    """Daily attendance page (read-only): status from biometric punches."""
    if not _can_view_attendance(request.user):
        raise PermissionDenied('You do not have permission to view attendance.')

    attendance_date = _parse_date(request.GET.get('date'))
    search = (request.GET.get('search') or '').strip()
    status_filter = (request.GET.get('status') or '').strip().lower()

    members_qs = active_members_for_date(attendance_date)
    if search:
        members_qs = members_qs.filter(
            Q(name__icontains=search)
            | Q(reg_no__icontains=search)
            | Q(phone__icontains=search)
        )

    records = {
        r.member_id: r
        for r in AttendanceRecord.objects.filter(
            date=attendance_date,
            member_id__in=members_qs.values_list('pk', flat=True),
        ).select_related('marked_by')
    }

    rows = []
    present_count = absent_count = unmarked_count = 0
    for member in members_qs:
        record = records.get(member.pk)
        status = record.status if record else ''
        if status == AttendanceRecord.STATUS_PRESENT:
            present_count += 1
        elif status == AttendanceRecord.STATUS_ABSENT:
            absent_count += 1
        else:
            unmarked_count += 1
        if status_filter == 'present' and status != AttendanceRecord.STATUS_PRESENT:
            continue
        if status_filter == 'absent' and status != AttendanceRecord.STATUS_ABSENT:
            continue
        if status_filter == 'unmarked' and status:
            continue
        rows.append({'member': member, 'record': record, 'status': status})

    paginator = Paginator(rows, 50)
    page_obj = paginator.get_page(request.GET.get('page'))

    from members.models import AttendanceIngestEvent, PunchLog
    from members.utils.punch_ingest import verify_label

    day_start = timezone.make_aware(datetime.combine(attendance_date, datetime.min.time()))
    day_end = timezone.make_aware(datetime.combine(attendance_date, datetime.max.time()))
    day_punches = list(
        PunchLog.objects.filter(punched_at__gte=day_start, punched_at__lte=day_end)
        .select_related('member')
        .order_by('-punched_at')[:30]
    )
    for punch in day_punches:
        punch.verify_label = verify_label(punch.verify_type)
    unmapped_punch_count = PunchLog.objects.filter(member__isnull=True).count()
    day_ingest_count = AttendanceIngestEvent.objects.filter(
        occurred_at_device__gte=day_start,
        occurred_at_device__lte=day_end,
    ).count()
    day_unmapped_ingest_count = AttendanceIngestEvent.objects.filter(
        occurred_at_device__gte=day_start,
        occurred_at_device__lte=day_end,
        match_state=AttendanceIngestEvent.MATCH_UNMAPPED,
    ).count()

    return render(request, 'members/attendance.html', {
        'attendance_date': attendance_date,
        'search': search,
        'status_filter': status_filter,
        'page_obj': page_obj,
        'present_count': present_count,
        'absent_count': absent_count,
        'unmarked_count': unmarked_count,
        'total_active': present_count + absent_count + unmarked_count,
        'can_mark': False,
        'can_export': _can_export_attendance(request.user),
        'day_punches': day_punches,
        'unmapped_punch_count': unmapped_punch_count,
        'day_ingest_count': day_ingest_count,
        'day_unmapped_ingest_count': day_unmapped_ingest_count,
    })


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
    attendance_date = _parse_date(request.GET.get('date'))
    return redirect(f"/members/attendance/?date={attendance_date.isoformat()}")
