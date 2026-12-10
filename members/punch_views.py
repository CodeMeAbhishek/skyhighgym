"""Staff UI for unmapped biometric punches."""

from __future__ import annotations

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST  # noqa: F401

from members.attendance_views import _can_mark_attendance, _can_view_attendance
from members.models import DeviceUserMapping, DevicePinUser, Member, PunchLog
from members.utils.device_mapping import ensure_member_device_mapping, upsert_device_from_sn
from members.utils.phone import normalize_member_phone, terminal_pin
from members.utils.punch_ingest import link_punch_to_member

logger = logging.getLogger(__name__)


@login_required
@require_http_methods(['GET', 'POST'])
def unmapped_punches(request):
    """List punches with no member match; link via DeviceUserMapping (optional phone set)."""
    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)
    if not _can_view_attendance(request.user):
        raise PermissionDenied('You do not have permission to view punches.')

    can_mark = _can_mark_attendance(request.user)

    if request.method == 'POST':
        if not can_mark:
            raise PermissionDenied('You do not have permission to map punches.')
        punch_id = request.POST.get('punch_id')
        punch = get_object_or_404(PunchLog.objects, pk=punch_id, member__isnull=True)
        action = (request.POST.get('action') or '').strip()
        device = upsert_device_from_sn(punch.device_sn) if punch.device_sn else None

        if action == 'link_member':
            member_id = request.POST.get('member_id')
            member = get_object_or_404(Member.objects, pk=member_id)
            try:
                pin = terminal_pin(punch.pin) or str(punch.pin).strip()
            except ValueError:
                pin = str(punch.pin).strip()
            ensure_member_device_mapping(
                member,
                device_user_id=pin,
                device=device,
                source=DeviceUserMapping.SOURCE_MANUAL_LINK,
                user=request.user,
            )
            for other in PunchLog.objects.filter(member__isnull=True, pin=punch.pin):
                link_punch_to_member(other, member)
            messages.success(
                request,
                f'Linked device PIN {punch.pin} to {member.name} ({member.reg_no}) '
                f'via mapping (phone unchanged) and marked Present.',
            )
        elif action == 'set_phone_and_link':
            member_id = request.POST.get('member_id')
            member = get_object_or_404(Member.objects, pk=member_id)
            try:
                phone = normalize_member_phone(request.POST.get('phone') or punch.pin)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect('members:unmapped_punches')
            if not phone:
                messages.error(request, 'Phone is required.')
                return redirect('members:unmapped_punches')
            clash = Member.all_objects.filter(phone=phone).exclude(pk=member.pk).first()
            if clash:
                messages.error(
                    request,
                    f'Phone {phone} already belongs to {clash.name} ({clash.reg_no}).',
                )
                return redirect('members:unmapped_punches')
            member.phone = phone
            member.save(update_fields=['phone'])
            try:
                pin = terminal_pin(phone) or terminal_pin(punch.pin) or str(punch.pin).strip()
            except ValueError:
                pin = str(punch.pin).strip()
            ensure_member_device_mapping(
                member,
                device_user_id=pin,
                device=device,
                source=DeviceUserMapping.SOURCE_MANUAL_LINK,
                user=request.user,
            )
            for other in PunchLog.objects.filter(member__isnull=True, pin=punch.pin):
                link_punch_to_member(other, member)
            # Also link punches matching the 10-digit PIN form
            if pin and pin != punch.pin:
                for other in PunchLog.objects.filter(member__isnull=True, pin=pin):
                    link_punch_to_member(other, member)
            messages.success(
                request,
                f'Set phone {phone} on {member.name}, created device mapping for PIN {pin}, '
                f'and linked matching punches.',
            )
        else:
            messages.error(request, 'Unknown action.')
        return redirect('members:unmapped_punches')

    qs = (
        PunchLog.objects.filter(member__isnull=True)
        .order_by('-punched_at')
    )
    search = (request.GET.get('search') or '').strip()
    if search:
        qs = qs.filter(
            Q(pin__icontains=search)
            | Q(device_sn__icontains=search)
            | Q(raw_line__icontains=search)
        )

    paginator = Paginator(qs, 50)
    page = paginator.get_page(request.GET.get('page'))
    members = Member.objects.order_by('name', 'reg_no')[:500]

    # Build PIN → device-side name map for hints
    page_pins = {p.pin for p in page.object_list if p.pin}
    pin_names = {
        dpu.pin: dpu
        for dpu in DevicePinUser.objects.filter(pin__in=page_pins)
        .select_related('matched_member')
    }
    # Build SN → device label map
    from members.models import Device as _Device
    _dev_map = {d.serial_number: d for d in _Device.objects.filter(is_active=True)}
    for punch in page.object_list:
        punch.device_pin_user = pin_names.get(punch.pin)
        dev = _dev_map.get(punch.device_sn or '')
        if dev:
            punch.device_label = (dev.name or dev.serial_number or '').split('(')[0].strip()
            punch.device_role = dev.device_type or ''
        else:
            punch.device_label = punch.device_sn or '—'
            punch.device_role = ''

    return render(
        request,
        'members/unmapped_punches.html',
        {
            'page_obj': page,
            'punches': page.object_list,
            'search': search,
            'can_mark': can_mark,
            'members': members,
            'unmapped_count': qs.count(),
        },
    )


@login_required
@require_POST
def sync_device_names(request):
    """Ask every active reader for its user list so unmapped PINs can be shown with the reader's names."""
    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)
    if not _can_mark_attendance(request.user):
        raise PermissionDenied('You do not have permission to perform this action.')

    from members.models import Device
    from members.utils.device_access import request_reader_roster

    devices = list(Device.objects.filter(is_active=True))
    for device in devices:
        request_reader_roster(device)
    updated = len(devices)

    if updated:
        messages.success(
            request,
            f'Asked {updated} reader(s) for their user lists. Refresh this page after a minute.',
        )
    else:
        messages.warning(
            request,
            'No active devices found. Register your devices first.',
        )
    return redirect('members:unmapped_punches')
