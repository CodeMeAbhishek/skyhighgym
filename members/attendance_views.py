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
from django.views.decorators.http import require_GET, require_http_methods, require_POST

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
@require_http_methods(['GET', 'POST'])
def attendance_desk(request):
    """Daily attendance page: mark Present / Absent for active members."""
    if not _can_view_attendance(request.user):
        raise PermissionDenied('You do not have permission to view attendance.')

    can_mark = _can_mark_attendance(request.user)
    attendance_date = _parse_date(request.GET.get('date') or request.POST.get('date'))
    search = (request.GET.get('search') or request.POST.get('search') or '').strip()
    status_filter = (request.GET.get('status') or '').strip().lower()

    if request.method == 'POST' and can_mark:
        action = (request.POST.get('action') or '').strip()
        if action == 'bulk_absent':
            members = active_members_for_date(attendance_date)
            if search:
                members = members.filter(
                    Q(name__icontains=search)
                    | Q(reg_no__icontains=search)
                    | Q(phone__icontains=search)
                )
            already = set(
                AttendanceRecord.objects.filter(
                    date=attendance_date,
                    member_id__in=members.values_list('pk', flat=True),
                ).values_list('member_id', flat=True)
            )
            created = 0
            for member in members.exclude(pk__in=already).iterator():
                AttendanceRecord.objects.create(
                    member=member,
                    date=attendance_date,
                    status=AttendanceRecord.STATUS_ABSENT,
                    marked_by=request.user,
                )
                created += 1
            messages.success(
                request,
                f'Marked {created} unmarked member(s) as Absent for {attendance_date.strftime("%d-%m-%Y")}.',
            )
            return redirect(
                f'{request.path}?date={attendance_date.isoformat()}'
                + (f'&search={search}' if search else '')
            )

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

    return render(request, 'members/attendance.html', {
        'attendance_date': attendance_date,
        'search': search,
        'status_filter': status_filter,
        'page_obj': page_obj,
        'present_count': present_count,
        'absent_count': absent_count,
        'unmarked_count': unmarked_count,
        'total_active': present_count + absent_count + unmarked_count,
        'can_mark': can_mark,
        'can_export': _can_export_attendance(request.user),
    })


@login_required
@require_POST
def attendance_mark(request):
    """Set Present or Absent for one member on a date (JSON or form POST)."""
    if not _can_mark_attendance(request.user):
        return JsonResponse({'ok': False, 'message': 'Permission denied.'}, status=403)

    member_id = request.POST.get('member_id')
    status = (request.POST.get('status') or '').strip().lower()
    attendance_date = _parse_date(request.POST.get('date'))
    notes = (request.POST.get('notes') or '').strip()[:255]

    if status not in (AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_ABSENT):
        return JsonResponse({'ok': False, 'message': 'Choose Present or Absent.'}, status=400)

    member = get_object_or_404(Member, pk=member_id)
    record, _created = AttendanceRecord.objects.update_or_create(
        member=member,
        date=attendance_date,
        defaults={
            'status': status,
            'marked_by': request.user,
            'notes': notes,
        },
    )

    wants_json = (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in (request.headers.get('Accept') or '')
    )
    payload = {
        'ok': True,
        'message': f'{member.name} marked {record.get_status_display()} for {attendance_date.strftime("%d-%m-%Y")}.',
        'member_id': member.pk,
        'status': record.status,
        'status_display': record.get_status_display(),
        'date': attendance_date.isoformat(),
    }
    if wants_json:
        return JsonResponse(payload)

    messages.success(request, payload['message'])
    next_url = (request.POST.get('next') or '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect(f"/members/attendance/?date={attendance_date.isoformat()}")


@login_required
@require_GET
def attendance_clear(request):
    """Clear a mark for a member on a date (back to unmarked)."""
    if not _can_mark_attendance(request.user):
        raise PermissionDenied('You do not have permission to change attendance.')

    member_id = request.GET.get('member_id')
    attendance_date = _parse_date(request.GET.get('date'))
    AttendanceRecord.objects.filter(member_id=member_id, date=attendance_date).delete()
    messages.info(request, f'Attendance cleared for {attendance_date.strftime("%d-%m-%Y")}.')
    search = (request.GET.get('search') or '').strip()
    q = f'?date={attendance_date.isoformat()}'
    if search:
        q += f'&search={search}'
    return redirect('/members/attendance/' + q)
