"""Dedicated list hubs for GymOwl parity: memberships + biometric devices."""

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .enhanced_permissions import has_model_permission
from .models import Device, DeviceUserMapping, MemberMembership


@login_required
def membership_list(request):
    """All membership periods (GymOwl Memberships list equivalent)."""
    if not (
        has_model_permission(request.user, 'MemberMembership', 'view')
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
    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(user)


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
    """Staff UI for biometric devices (GymOwl Biometric list) + door automation."""
    _require_device_staff(request.user)

    from django.contrib import messages
    from django.core.paginator import Paginator
    from django.shortcuts import redirect

    from members.models import GymProfileSettings, PunchLog

    profile = GymProfileSettings.load()

    if request.method == 'POST' and request.POST.get('form') == 'door_automation':
        def _flag(name):
            return bool(request.POST.get(name))

        profile.auto_enroll_new_members = _flag('auto_enroll_new_members')
        profile.auto_enroll_on_renewal = _flag('auto_enroll_on_renewal')
        profile.auto_block_on_expiry = _flag('auto_block_on_expiry')
        try:
            profile.device_block_grace_days = max(0, int(request.POST.get('device_block_grace_days') or 0))
        except (ValueError, TypeError):
            profile.device_block_grace_days = 0
        profile.auto_block_on_freeze = _flag('auto_block_on_freeze')
        profile.auto_unblock_on_unfreeze = _flag('auto_unblock_on_unfreeze')
        profile.auto_enroll_on_transfer = _flag('auto_enroll_on_transfer')
        profile.auto_remove_on_member_delete = _flag('auto_remove_on_member_delete')
        profile.save(update_fields=[
            'auto_enroll_new_members',
            'auto_enroll_on_renewal',
            'auto_block_on_expiry',
            'device_block_grace_days',
            'auto_block_on_freeze',
            'auto_unblock_on_unfreeze',
            'auto_enroll_on_transfer',
            'auto_remove_on_member_delete',
            'updated_at',
        ])
        messages.success(request, 'Door automation saved.')
        return redirect('members:device_list')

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
            'profile': profile,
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
@require_POST
def device_roster_refresh(request, pk):
    """Ask the reader for its full user list; the Roster page fills in about a minute."""
    _require_device_staff(request.user)
    from django.contrib import messages
    from django.shortcuts import get_object_or_404, redirect

    from members.utils.device_access import request_reader_roster

    device = get_object_or_404(Device, pk=pk)
    request_reader_roster(device)
    messages.success(
        request,
        f'Asked {device.name or device.serial_number} for its user list. It sends everyone it holds, '
        'which takes several minutes; reload this page then.',
    )
    return redirect('members:device_roster', pk=device.pk)


@login_required
@require_POST
def device_resend_punches(request, pk):
    """Ask the reader to re-send the last 30 days of punches (recovers missed / historical ATTLOG)."""
    _require_device_staff(request.user)
    from django.contrib import messages
    from django.shortcuts import get_object_or_404, redirect

    from members.utils.device_access import request_punch_reupload

    device = get_object_or_404(Device, pk=pk)
    request_punch_reupload(device, days=30)
    messages.success(
        request,
        f'Asked {device.name or device.serial_number} to re-send the last 30 days of punches. '
        'Punches already recorded are skipped. Keep the reader online while it uploads.',
    )
    return redirect('members:device_list')


PUSH_BATCH_SIZE = 50  # one command per poll (~1/s when busy): BLOCKs queued meanwhile wait under a minute


@login_required
@require_POST
def device_push_all(request, pk):
    """
    Queue ENROLL for non-blocked members who are missing from this reader's user list, at most
    PUSH_BATCH_SIZE per click. Needs a roster from the reader first. Returns JSON for the fetch-based UI.
    """
    from django.http import JsonResponse
    from django.shortcuts import get_object_or_404

    _require_device_staff(request.user)

    from members.models import DeviceCommandLog, DevicePinUser, GymProfileSettings, Member
    from members.utils.device_access import device_commands_live, push_member_access

    if not GymProfileSettings.load().allow_push_fingerprint:
        return JsonResponse({'error': 'Biometric push is disabled in Configuration.'}, status=403)

    device = get_object_or_404(Device, pk=pk)
    on_reader = set(DevicePinUser.objects.filter(device_sn=device.serial_number).values_list('pin', flat=True))
    if not on_reader:
        return JsonResponse(
            {'error': 'This reader has not sent its user list yet. Click "Refresh from reader", wait a minute, then try again.'},
            status=409,
        )

    missing = []
    for member in Member.objects.filter(is_device_blocked=False).exclude(phone__isnull=True).exclude(phone='').order_by('pk'):
        pin = member.terminal_pin
        if pin and pin not in on_reader:
            missing.append((member, pin))
    batch = missing[:PUSH_BATCH_SIZE]

    live = device_commands_live()
    for member, pin in batch:
        log = DeviceCommandLog.objects.create(
            member=member,
            action=DeviceCommandLog.ACTION_ENROLL,
            status=DeviceCommandLog.STATUS_QUEUED if live else DeviceCommandLog.STATUS_DRY_RUN,
            device_user_id=pin,
            detail=f'Bulk push to {device.name or device.serial_number}',
            requested_by=request.user,
        )
        if live:
            push_member_access(pin, member.name, log, devices=[device], include_biodata=True)
            from members.utils.device_access import push_member_userpic
            push_member_userpic(member, log, devices=[device])

    return JsonResponse({'queued': len(batch) if live else 0, 'remaining': len(missing) - len(batch), 'live': live})


# ── Cron webhook ─────────────────────────────────────────────────────────────

from django.conf import settings
from django.http import HttpResponseForbidden
from django.views.decorators.csrf import csrf_exempt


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

    # Layer 3: pre-scheduled blocks
    sched = execute_pending_scheduled_blocks()

    # Layer 2 (sweep): same logic as block_expired_members management command
    gym = GymProfileSettings.load()
    blocked = 0
    if gym.auto_block_on_expiry and gym.allow_push_fingerprint:
        grace_days = gym.device_block_grace_days or 0
        from django.utils import timezone
        from members.utils.punch_ingest import member_should_skip_expiry_block
        today = timezone.localdate()
        candidates = Member.objects.filter(
            is_device_blocked=False,
            phone__isnull=False,
        ).exclude(phone='')
        for member in candidates.iterator():
            if not member.terminal_pin:
                continue
            memberships = list(MemberMembership.objects.filter(member=member))
            if not memberships:
                # Never had a membership — skip (nothing to expire)
                continue
            for mm in memberships:
                mm.refresh_status(save=True)
            if member_should_skip_expiry_block(member, today, grace_days=grace_days):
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

    from members.utils.device_access import process_pending_sale_device_syncs
    from members.utils.device_reconcile import reconcile_device_access

    # Sale outbox relay: ENROLL/UNBLOCK that missed on_commit (crash after commit).
    sale_sync = process_pending_sale_device_syncs(limit=50)
    reconcile = reconcile_device_access(dry_run=False)

    return JsonResponse({
        'ok': True,
        'scheduled_executed': sched['executed'],
        'sweep_blocked': blocked,
        'sale_device_sync': sale_sync,
        'reconcile_blocked': reconcile['blocked'],
        'reconcile_missing': reconcile['missing'],
    })


@csrf_exempt
@require_POST
def cron_expiry_reminders(request, token):
    """
    Daily webhook (Supabase pg_cron): due SMS, 7-day member emails,
    and owner digest (same job as manage.py send_expiry_reminders).
    Birthday wishes use cron_birthday_wishes on their own clock.
    """
    expected = getattr(settings, 'CRON_SECRET_TOKEN', '') or ''
    if not expected or token != expected:
        return HttpResponseForbidden('Invalid token')

    from members.utils.expiry_reminders import run_expiry_reminders_job

    result = run_expiry_reminders_job()
    return JsonResponse({
        'ok': True,
        'due': result.get('sms_due', {}),
        'birthday': result.get('sms_birthday', {}),
        'member_email': result.get('member_email', {}),
        'owner_digest': result.get('owner_digest', {}),
    })


@csrf_exempt
@require_POST
def cron_birthday_wishes(request, token):
    """Daily webhook (Supabase pg_cron): birthday SMS/email only."""
    expected = getattr(settings, 'CRON_SECRET_TOKEN', '') or ''
    if not expected or token != expected:
        return HttpResponseForbidden('Invalid token')

    from members.utils.member_notify import run_birthday_sms

    result = run_birthday_sms()
    return JsonResponse({
        'ok': True,
        'birthday': result,
    })


@login_required
def sms_settings(request):
    """Gateway hub for TextBee SMS phone (Door-access shape; masters stay on Configuration)."""
    _require_device_staff(request.user)

    from django.conf import settings as dj_settings
    from django.contrib import messages
    from django.shortcuts import redirect

    from members.models import GymProfileSettings
    from members.utils import textbee as textbee_client

    profile = GymProfileSettings.load()

    if request.method == 'POST' and request.POST.get('form') == 'sms_device_link':
        code = (request.POST.get('pairing_code') or '').strip()
        name = (request.POST.get('device_name') or '').strip()
        ok, msg = textbee_client.approve_device_link(code, name=name, make_default=True)
        if ok:
            messages.success(request, msg)
        else:
            messages.error(request, msg)
        return redirect('members:sms_settings')

    devices, devices_error = [], ''
    if textbee_client.textbee_configured():
        devices, devices_error = textbee_client.list_devices()

    configured = textbee_client.textbee_configured()
    base_url = textbee_client.textbee_base_url()
    env_device_id = (getattr(dj_settings, 'TEXTBEE_DEVICE_ID', '') or '').strip()
    can_approve = bool(
        (getattr(dj_settings, 'TEXTBEE_EMAIL', '') or '').strip()
        and (getattr(dj_settings, 'TEXTBEE_PASSWORD', '') or '').strip()
    )

    return render(
        request,
        'members/sms_settings.html',
        {
            'profile': profile,
            'textbee_configured': configured,
            'textbee_base_url': base_url,
            'textbee_devices': devices,
            'textbee_devices_error': devices_error,
            'textbee_env_device_id': env_device_id,
            'textbee_can_approve': can_approve,
            'textbee_api_key_set': configured,
        },
    )
