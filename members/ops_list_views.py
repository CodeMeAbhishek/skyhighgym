"""Dedicated list hubs for GymOwl parity: memberships + biometric devices."""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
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
    """Caption for the devices list showing last ADMS punch time per active device."""
    from django.utils import timezone

    from members.models import Device

    devices = list(Device.objects.filter(is_active=True).order_by('name', 'serial_number')[:4])
    if not devices:
        return {'state': 'off', 'label': 'No devices registered.'}

    now = timezone.now()
    seen_times = [d.last_seen_at for d in devices if d.last_seen_at]
    if not seen_times:
        return {'state': 'unknown', 'label': 'No punches received yet from any device.'}

    latest = max(seen_times)
    local = timezone.localtime(latest)
    minutes_ago = int((now - latest).total_seconds() / 60)
    if minutes_ago <= 15:
        label = f'Last punch {local.strftime("%H:%M")} · {len(devices)} device(s) active'
        return {'state': 'ok', 'label': label}
    when = local.strftime('%d-%m-%Y %H:%M')
    return {'state': 'quiet', 'label': f'Last punch {when} · {len(devices)} device(s) registered'}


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


@login_required
def device_roster(request, pk):
    """
    Show all users enrolled on a device (from last USERINFO sync).
    Highlights mismatches: orphan PINs on device with no member, and members
    with an active mapping but not yet seen in a USERINFO sync.
    """
    _require_device_staff(request.user)
    from django.db.models import OuterRef, Subquery
    from django.shortcuts import get_object_or_404

    from .models import DevicePinUser, Member

    device = get_object_or_404(Device, pk=pk)
    q = (request.GET.get('q') or '').strip()

    roster_qs = DevicePinUser.objects.filter(device_sn=device.serial_number).select_related('matched_member').order_by('pin')
    if q:
        roster_qs = roster_qs.filter(Q(pin__icontains=q) | Q(name__icontains=q))

    page_obj = Paginator(roster_qs, 50).get_page(request.GET.get('page'))

    # Members with active mapping to this device but no DevicePinUser record
    enrolled_pins = set(DevicePinUser.objects.filter(device_sn=device.serial_number).values_list('pin', flat=True))
    missing_qs = (
        DeviceUserMapping.objects.filter(device=device, is_active=True)
        .select_related('member')
        .exclude(device_user_id__in=enrolled_pins)
        if not q else DeviceUserMapping.objects.none()
    )

    return render(request, 'members/device_roster.html', {
        'device': device,
        'page_obj': page_obj,
        'roster': page_obj,
        'missing_members': list(missing_qs[:50]),
        'q': q,
        'total_enrolled': DevicePinUser.objects.filter(device_sn=device.serial_number).count(),
    })


@login_required
def device_push_all(request, pk):
    """
    POST: Queue ENROLL commands for all active, non-blocked members with a
    terminal_pin and an active mapping to this device.
    Returns JSON for fetch-based UI.
    """
    from django.http import JsonResponse
    from django.shortcuts import get_object_or_404
    from django.views.decorators.http import require_POST

    if request.method != 'POST':
        return JsonResponse({'error': 'POST only'}, status=405)

    _require_device_staff(request.user)

    from members.models import GymProfileSettings
    from members.utils.device_access import _enroll_cmd_body, _next_cmd_id, device_commands_live

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint:
        return JsonResponse({'error': 'Biometric push is disabled in Configuration.'}, status=403)

    device = get_object_or_404(Device, pk=pk)

    from members.models import DeviceCommandLog, DeviceCommandQueue, Member

    members_qs = (
        Member.objects.filter(is_device_blocked=False, phone__isnull=False)
        .exclude(phone='')
        .select_related()
    )

    queued = 0
    for member in members_qs:
        pin = member.terminal_pin
        if not pin:
            continue
        cmd_body = _enroll_cmd_body(pin, member.name)
        log = DeviceCommandLog.objects.create(
            member=member,
            action=DeviceCommandLog.ACTION_ENROLL,
            status=DeviceCommandLog.STATUS_QUEUED if device_commands_live() else DeviceCommandLog.STATUS_DRY_RUN,
            device_user_id=pin,
            detail=f'Bulk push to {device.name or device.serial_number}',
            requested_by=request.user,
        )
        if device_commands_live():
            DeviceCommandQueue.objects.create(
                device=device,
                cmd_id=_next_cmd_id(device),
                cmd_body=cmd_body,
                linked_log=log,
            )
            queued += 1

    return JsonResponse({'queued': queued, 'live': device_commands_live()})


# ── Cron webhook ─────────────────────────────────────────────────────────────

from django.conf import settings
from django.http import HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST


@csrf_exempt
@require_POST
def cron_block_expired(request, token):
    """
    Secure webhook called by Supabase pg_cron hourly.
    Runs all pending scheduled blocks + the standard expired-member sweep.
    Token must match CRON_SECRET_TOKEN env var.
    """
    expected = getattr(settings, 'CRON_SECRET_TOKEN', '') or ''
    if not expected or token != expected:
        return HttpResponseForbidden('Invalid token')

    from members.utils.scheduled_blocks import execute_pending_scheduled_blocks
    from members.models import DeviceCommandLog, GymProfileSettings, Member, MemberMembership
    from members.utils.device_access import queue_device_command
    from datetime import timedelta

    # Layer 3: pre-scheduled blocks
    sched = execute_pending_scheduled_blocks()

    # Layer 2 (sweep): same logic as block_expired_members management command
    gym = GymProfileSettings.load()
    blocked = 0
    if gym.auto_block_on_expiry and gym.allow_push_fingerprint:
        grace_days = gym.device_block_grace_days or 0
        from django.utils import timezone
        cutoff = timezone.now().date() - timedelta(days=grace_days)
        candidates = Member.objects.filter(
            is_device_blocked=False,
            phone__isnull=False,
        ).exclude(phone='')
        for member in candidates.iterator():
            if not member.terminal_pin:
                continue
            latest = (
                MemberMembership.objects.filter(member=member)
                .order_by('-start_date', '-pk')
                .first()
            )
            if latest is None:
                # Never had a membership — skip (nothing to expire)
                continue
            elif latest.status in (MemberMembership.STATUS_ACTIVE, MemberMembership.STATUS_FROZEN):
                continue
            elif latest.end_date and latest.end_date >= cutoff:
                continue
            try:
                queue_device_command(
                    member,
                    action=DeviceCommandLog.ACTION_BLOCK,
                    requested_by=None,
                    detail='auto: expired member (webhook sweep)',
                )
                blocked += 1
            except Exception:
                pass

    return JsonResponse({
        'ok': True,
        'scheduled_executed': sched['executed'],
        'sweep_blocked': blocked,
    })
