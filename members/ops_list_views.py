"""Dedicated list hubs for GymOwl parity: memberships + biometric devices."""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import render
from django.utils import timezone

from .enhanced_permissions import has_model_permission
from .models import Device, DeviceUserMapping, MemberMembership


@login_required
def membership_list(request):
    """All membership periods (GymOwl Memberships list equivalent)."""
    if not (
        has_model_permission(request.user, 'Member', 'view')
        or has_model_permission(request.user, 'MemberMembership', 'view')
        or request.user.is_superuser
    ):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied

    today = timezone.now().date()
    qs = (
        MemberMembership.objects.select_related('member', 'package')
        .order_by('-start_date', '-id')
    )
    status = (request.GET.get('status') or '').strip().upper()
    program = (request.GET.get('program') or '').strip().upper()
    q = (request.GET.get('q') or '').strip()

    if status == 'ACTIVE':
        qs = qs.filter(
            start_date__lte=today,
            end_date__gte=today,
            status=MemberMembership.STATUS_ACTIVE,
            is_suspended=False,
            freeze_pending=False,
        )
    elif status == 'UPCOMING':
        qs = qs.filter(start_date__gt=today)
    elif status == 'EXPIRED':
        qs = qs.filter(Q(end_date__lt=today) | Q(status=MemberMembership.STATUS_EXPIRED))
    elif status == 'FROZEN':
        qs = qs.filter(Q(status=MemberMembership.STATUS_FROZEN) | Q(is_suspended=True))
    elif status == 'TRANSFERRED':
        qs = qs.filter(status=MemberMembership.STATUS_TRANSFERRED)

    if program in ('GP', 'PP'):
        qs = qs.filter(program_type=program)

    if q:
        qs = qs.filter(
            Q(member__name__icontains=q)
            | Q(member__reg_no__icontains=q)
            | Q(member__phone__icontains=q)
            | Q(plan__icontains=q)
        )

    page = Paginator(qs, 25).get_page(request.GET.get('page'))
    return render(
        request,
        'members/membership_list.html',
        {
            'page_obj': page,
            'memberships': page,
            'status': status,
            'program': program,
            'q': q,
            'counts': {
                'all': MemberMembership.objects.count(),
                'active': MemberMembership.objects.filter(
                    start_date__lte=today,
                    end_date__gte=today,
                    status=MemberMembership.STATUS_ACTIVE,
                    is_suspended=False,
                    freeze_pending=False,
                ).count(),
                'upcoming': MemberMembership.objects.filter(start_date__gt=today).count(),
                'expired': MemberMembership.objects.filter(
                    Q(end_date__lt=today) | Q(status=MemberMembership.STATUS_EXPIRED)
                ).count(),
                'frozen': MemberMembership.objects.filter(
                    Q(status=MemberMembership.STATUS_FROZEN) | Q(is_suspended=True)
                ).count(),
            },
        },
    )


def _require_device_staff(user):
    if not (user.is_staff or user.is_superuser):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied


def _device_sync_caption():
    """Compact Fly pull caption for the devices list (no live hardware)."""
    from django.core.cache import cache
    from django.utils.dateparse import parse_datetime
    from django.utils import timezone

    from gym_manager.context_processors import FLY_SYNC_CACHE_KEY
    from members.utils.punch_pull import fly_pull_configured

    if not fly_pull_configured():
        return {'state': 'off', 'label': 'Attendance sync is not set up on this server.'}

    sync = cache.get(FLY_SYNC_CACHE_KEY)
    if not isinstance(sync, dict):
        return {'state': 'unknown', 'label': 'No recent attendance sync attempt yet.'}

    ok = sync.get('ok')
    at = parse_datetime(str(sync.get('at') or '')) if sync.get('at') else None
    if at and timezone.is_naive(at):
        at = timezone.make_aware(at, timezone.get_current_timezone())
    when = timezone.localtime(at).strftime('%d-%m-%Y %H:%M') if at else '—'
    if ok is False:
        return {'state': 'down', 'label': f'Attendance sync unreachable · last attempt {when}'}
    if ok:
        return {'state': 'ok', 'label': f'Attendance sync OK · last update {when}'}
    return {'state': 'unknown', 'label': f'Attendance sync status unknown · {when}'}


def _clear_header_device_cache():
    from django.core.cache import cache
    from gym_manager.context_processors import HEADER_DEVICE_CACHE_KEY

    cache.delete(HEADER_DEVICE_CACHE_KEY)


@login_required
def device_list(request):
    """Staff UI for biometric devices (GymOwl Biometric list)."""
    _require_device_staff(request.user)

    from django.core.paginator import Paginator

    from members.models import PunchLog

    devices_qs = Device.objects.all().order_by('name', 'serial_number')
    page_obj = Paginator(devices_qs, 25).get_page(request.GET.get('page'))
    mapping_count = DeviceUserMapping.objects.filter(is_active=True).count()
    unmapped_count = PunchLog.objects.filter(member__isnull=True).count()
    return render(
        request,
        'members/device_list.html',
        {
            'devices': page_obj,
            'page_obj': page_obj,
            'mapping_count': mapping_count,
            'unmapped_count': unmapped_count,
            'sync_caption': _device_sync_caption(),
            'unmapped_url': 'members:unmapped_punches',
        },
    )


@login_required
def device_create(request):
    """Add a terminal registry row (metadata only — no live device command)."""
    _require_device_staff(request.user)
    from django.contrib import messages
    from django.shortcuts import redirect

    from .forms import DeviceStaffForm

    form = DeviceStaffForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        device = form.save()
        _clear_header_device_cache()
        messages.success(request, f'Device {device.serial_number} registered.')
        return redirect('members:device_list')
    return render(
        request,
        'members/device_form.html',
        {'form': form, 'title': 'Add biometric device', 'is_edit': False},
    )


@login_required
def device_edit(request, pk):
    """Edit terminal registry metadata (no live device command)."""
    _require_device_staff(request.user)
    from django.contrib import messages
    from django.shortcuts import get_object_or_404, redirect

    from .forms import DeviceStaffForm

    device = get_object_or_404(Device, pk=pk)
    form = DeviceStaffForm(request.POST or None, instance=device)
    if request.method == 'POST' and form.is_valid():
        device = form.save()
        _clear_header_device_cache()
        messages.success(request, f'Device {device.serial_number} updated.')
        return redirect('members:device_list')
    return render(
        request,
        'members/device_form.html',
        {'form': form, 'title': 'Edit biometric device', 'is_edit': True, 'device': device},
    )
