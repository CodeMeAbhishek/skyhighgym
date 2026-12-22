"""
Staff mobile API for the member-photo APK.

Endpoints under /api/mobile/ — Bearer token auth (CSRF-exempt).
Photo → Cloudinary profile + USERPIC to door readers (not face-unlock BIODATA).
"""
from __future__ import annotations

import json

from django.db.models import Prefetch
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from members.enhanced_permissions import has_model_permission
from members.mobile_auth import (
    authenticate_staff,
    employee_for_user,
    mobile_login_required,
)
from members.models import Employee, Member, MemberMembership, MobileStaffToken


def _json_body(request) -> dict:
    if request.content_type and 'application/json' in request.content_type:
        try:
            raw = request.body.decode('utf-8') if request.body else ''
            return json.loads(raw) if raw.strip() else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
    return {}


def _can_view_members(user) -> bool:
    return has_model_permission(user, 'Member', 'view')


def can_open_vault(user) -> bool:
    from members.mobile_vault_api import can_open_vault as _can_open_vault

    return _can_open_vault(user)


def _can_view_staff(user) -> bool:
    # Any signed-in photo-app user can see staff names for photo upload.
    return bool(user and user.is_authenticated)


def _can_edit_staff_photo(user) -> bool:
    return bool(user and user.is_authenticated)


def _can_edit_member_photo(user) -> bool:
    if not (
        has_model_permission(user, 'Member', 'change')
        or has_model_permission(user, 'Member', 'edit_profile')
    ):
        return False
    from members.utils.gym_config import gym_config_allows

    return gym_config_allows(user, 'allow_edit_member_profile')


def _member_photo_payload(member: Member) -> dict:
    from members.utils.member_photos import member_photo_display_url

    url = member_photo_display_url(member, width=400) or ''
    version = int(getattr(member, 'photo_version', 0) or 0)
    return {
        'photo_url': url,
        'has_photo': bool(member.has_photo),
        'photo_version': version,
    }


def _serialize_member_card(member: Member) -> dict:
    membership = None
    try:
        memberships = list(member.memberships.all())
        membership = memberships[0] if memberships else None
    except Exception:
        membership = None

    status = ''
    end_date = None
    package = ''
    if membership is not None:
        try:
            status = membership.get_status() or ''
        except Exception:
            status = membership.status or ''
        end_date = membership.end_date.isoformat() if membership.end_date else None
        package = (membership.package.name if getattr(membership, 'package_id', None) else '') or (
            membership.plan or ''
        )

    base = {
        'id': member.pk,
        'name': member.name or '',
        'reg_no': member.reg_no or '',
        'phone': member.phone or '',
        'email': member.email or '',
        'status': status,
        'end_date': end_date,
        'package': package,
    }
    base.update(_member_photo_payload(member))
    return base


def _user_payload(user, emp) -> dict:
    return {
        'id': user.pk,
        'email': user.email or '',
        'username': user.username,
        'name': (emp.name if emp else '') or user.get_full_name() or user.username,
        'is_superuser': bool(user.is_superuser),
        'job_role': (emp.job_role if emp else '') or '',
        'can_view_members': _can_view_members(user),
        'can_edit_member_photo': _can_edit_member_photo(user),
        'can_view_staff': _can_view_staff(user),
        'can_edit_staff_photo': _can_edit_staff_photo(user),
        'can_open_vault': can_open_vault(user),
        'can_view_notifications': can_open_vault(user),
    }


def _brand_payload() -> dict:
    from gym_manager.brand import gym_accent_color, gym_accent_text_color, gym_name, gym_short_name
    from members.utils.gym_logo import gym_logo_display_url

    return {
        'gym_name': gym_name(),
        'gym_short_name': gym_short_name(),
        'accent_color': gym_accent_color() or '#F97316',
        'accent_text_color': gym_accent_text_color() or '#ffffff',
        'logo_url': gym_logo_display_url(width=240) or '',
    }


@csrf_exempt
@require_POST
def mobile_login(request):
    body = _json_body(request)
    email = (body.get('email') or body.get('username') or request.POST.get('email') or '').strip()
    password = body.get('password') or request.POST.get('password') or ''

    user, err = authenticate_staff(email, password, request=request)
    if err:
        return JsonResponse({'ok': False, 'error': err}, status=401)

    token = MobileStaffToken.issue_for_user(user)
    emp = employee_for_user(user)
    try:
        from members.audit_utils import log_audit
        from members.utils.owner_notifications import record_login_event

        log_audit(
            model_name='User',
            object_id=user.pk,
            action='LOGIN',
            after_data={
                'username': user.username,
                'is_superuser': user.is_superuser,
                'is_staff': user.is_staff,
                'login_type': 'mobile',
            },
            user=user,
            request=request,
            reason='Mobile photo app login',
        )
        record_login_event(user, 'LOGIN', request, surface='mobile')
    except Exception:
        pass
    return JsonResponse({
        'ok': True,
        'token': token.key,
        'user': _user_payload(user, emp),
        'brand': _brand_payload(),
    })


@csrf_exempt
@require_POST
@mobile_login_required
def mobile_logout(request):
    token = getattr(request, 'mobile_token', None)
    user = request.user
    try:
        from members.audit_utils import log_audit
        from members.utils.owner_notifications import record_login_event

        log_audit(
            model_name='User',
            object_id=user.pk,
            action='LOGOUT',
            after_data={
                'username': user.username,
                'is_superuser': user.is_superuser,
                'is_staff': user.is_staff,
                'login_type': 'mobile',
            },
            user=user,
            request=request,
            reason='Mobile photo app logout',
        )
        record_login_event(user, 'LOGOUT', request, surface='mobile')
    except Exception:
        pass
    if token is not None and token.revoked_at is None:
        token.revoked_at = timezone.now()
        token.save(update_fields=['revoked_at'])
    return JsonResponse({'ok': True})


@csrf_exempt
@require_GET
@mobile_login_required
def mobile_me(request):
    user = request.user
    emp = employee_for_user(user)
    from members.utils.member_photos import member_photos_enabled, cloudinary_configured

    return JsonResponse({
        'ok': True,
        'user': _user_payload(user, emp),
        'brand': _brand_payload(),
        'photos_enabled': bool(member_photos_enabled() and cloudinary_configured()),
    })


def _membership_prefetch():
    return Prefetch(
        'memberships',
        queryset=MemberMembership.objects.select_related('package').order_by(
            '-end_date', '-id'
        ),
    )


@csrf_exempt
@require_GET
@mobile_login_required
def mobile_member_search(request):
    """Search members, or browse a paginated directory when q is empty / short."""
    if not _can_view_members(request.user):
        return JsonResponse({'ok': False, 'error': 'You do not have permission to view members.'}, status=403)

    from .filters import filter_member_search

    q = (request.GET.get('q') or request.GET.get('search') or '').strip()
    try:
        page = max(int(request.GET.get('page') or 1), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = min(max(int(request.GET.get('page_size') or request.GET.get('limit') or 25), 1), 50)
    except (TypeError, ValueError):
        page_size = 25

    qs = Member.objects.all()
    if len(q) >= 2:
        qs = filter_member_search(qs, 'search', q)

    qs = qs.prefetch_related(_membership_prefetch()).order_by('name', 'pk')
    total = qs.count()
    offset = (page - 1) * page_size
    page_qs = list(qs[offset : offset + page_size])
    results = [_serialize_member_card(m) for m in page_qs]
    has_more = offset + len(results) < total

    return JsonResponse({
        'ok': True,
        'results': results,
        'q': q,
        'page': page,
        'page_size': page_size,
        'total': total,
        'has_more': has_more,
    })


@csrf_exempt
@require_GET
@mobile_login_required
def mobile_member_detail(request, pk: int):
    if not _can_view_members(request.user):
        return JsonResponse({'ok': False, 'error': 'You do not have permission to view members.'}, status=403)

    member = get_object_or_404(
        Member.objects.prefetch_related(_membership_prefetch()),
        pk=pk,
    )
    return JsonResponse({'ok': True, 'member': _serialize_member_card(member)})


@csrf_exempt
@require_http_methods(['POST'])
@mobile_login_required
def mobile_member_photo_upload(request, pk: int):
    if not _can_edit_member_photo(request.user):
        return JsonResponse(
            {'ok': False, 'error': 'You do not have permission to update member photos.'},
            status=403,
        )

    from members.utils.member_photos import (
        cloudinary_configured,
        member_photos_enabled,
        save_member_photo_from_upload,
    )

    if not member_photos_enabled() or not cloudinary_configured():
        return JsonResponse(
            {'ok': False, 'error': 'Member photos are not enabled on this server.'},
            status=503,
        )

    member = get_object_or_404(Member.objects, pk=pk)
    uploaded = request.FILES.get('photo')
    if not uploaded:
        return JsonResponse({'ok': False, 'error': 'Missing photo file (field name: photo).'}, status=400)

    ok, message = save_member_photo_from_upload(member, uploaded)
    if not ok:
        return JsonResponse(
            {'ok': False, 'error': message or 'Photo upload failed.'},
            status=400,
        )

    # Refresh cloudinary id after save
    member.refresh_from_db(fields=['photo_cloudinary_id', 'photo'])

    userpic_queued = 0
    userpic_message = ''
    try:
        from members.models import GymProfileSettings
        from members.utils.device_access import push_member_userpic

        gym = GymProfileSettings.load()
        pin = getattr(member, 'terminal_pin', None) or ''
        if gym.allow_push_fingerprint and pin:
            userpic_queued = int(push_member_userpic(member) or 0)
            if userpic_queued:
                userpic_message = (
                    'Profile photo saved. The small picture on the door check-in '
                    'screen will update when the readers next sync (usually within a minute).'
                )
            else:
                userpic_message = (
                    'Profile photo saved. Could not send the door check-in picture '
                    '(readers offline or push is off). Try again from Desk → Biometric if needed.'
                )
        else:
            userpic_message = (
                'Profile photo saved. Door check-in picture was not sent '
                '(door push is off, or this member has no door PIN).'
            )
    except Exception:
        userpic_message = (
            'Profile photo saved. Could not update the door check-in picture; '
            'try again from the desk app if needed.'
        )

    photo_payload = _member_photo_payload(member)
    return JsonResponse({
        'ok': True,
        'photo_url': photo_payload['photo_url'],
        'has_photo': photo_payload['has_photo'],
        'photo_version': photo_payload['photo_version'],
        'userpic_queued': userpic_queued,
        'message': userpic_message or 'Profile photo saved.',
        'face_unlock_note': (
            'This does not enroll face unlock. The member still needs one face scan '
            'at either door for biometric access. The phone photo only updates their '
            'profile photo and the small picture shown when they check in.'
        ),
    })


def _staff_photo_payload(employee: Employee) -> dict:
    from members.utils.employee_photos import employee_photo_display_url

    url = employee_photo_display_url(employee, width=400) or ''
    has_photo = bool((employee.photo_cloudinary_id or '').strip() or employee.photo)
    version = 0
    if employee.updated_at:
        version = int(employee.updated_at.timestamp())
    return {
        'photo_url': url,
        'has_photo': has_photo,
        'photo_version': version,
    }


def _serialize_staff_card(employee: Employee) -> dict:
    base = {
        'id': employee.pk,
        'kind': 'staff',
        'name': employee.name or '',
        'phone': employee.phone or '',
        'email': employee.email or '',
        'role': employee.job_roles_display or '',
        'status': 'Active' if employee.is_active else 'Inactive',
    }
    base.update(_staff_photo_payload(employee))
    return base


def _page_args(request):
    try:
        page = max(int(request.GET.get('page') or 1), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = min(max(int(request.GET.get('page_size') or request.GET.get('limit') or 25), 1), 50)
    except (TypeError, ValueError):
        page_size = 25
    return page, page_size


@csrf_exempt
@require_GET
@mobile_login_required
def mobile_staff_search(request):
    """List staff names for photo upload, or search by name, phone, or email."""
    if not _can_view_staff(request.user):
        return JsonResponse({'ok': False, 'error': 'You do not have permission to view staff.'}, status=403)

    from django.db.models import Q

    q = (request.GET.get('q') or request.GET.get('search') or '').strip()
    page, page_size = _page_args(request)
    qs = Employee.objects.all().order_by('name', 'pk')
    if q:
        digits = ''.join(ch for ch in q if ch.isdigit())
        match = Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q)
        if digits:
            match |= Q(phone__icontains=digits)
        qs = qs.filter(match)

    total = qs.count()
    offset = (page - 1) * page_size
    rows = list(qs[offset: offset + page_size])
    results = [_serialize_staff_card(emp) for emp in rows]
    return JsonResponse({
        'ok': True,
        'results': results,
        'q': q,
        'page': page,
        'page_size': page_size,
        'total': total,
        'has_more': offset + len(results) < total,
    })


@csrf_exempt
@require_GET
@mobile_login_required
def mobile_staff_detail(request, pk: int):
    if not _can_view_staff(request.user):
        return JsonResponse({'ok': False, 'error': 'You do not have permission to view staff.'}, status=403)
    employee = get_object_or_404(Employee.objects, pk=pk)
    return JsonResponse({'ok': True, 'staff': _serialize_staff_card(employee)})


@csrf_exempt
@require_http_methods(['POST'])
@mobile_login_required
def mobile_staff_photo_upload(request, pk: int):
    if not _can_edit_staff_photo(request.user):
        return JsonResponse(
            {'ok': False, 'error': 'You do not have permission to update staff photos.'},
            status=403,
        )

    from members.utils.employee_photos import save_employee_photo
    from members.utils.member_photos import cloudinary_configured, member_photos_enabled

    if not member_photos_enabled() or not cloudinary_configured():
        return JsonResponse(
            {'ok': False, 'error': 'Photos are not enabled on this server.'},
            status=503,
        )

    employee = get_object_or_404(Employee.objects, pk=pk)
    uploaded = request.FILES.get('photo')
    if not uploaded:
        return JsonResponse({'ok': False, 'error': 'Missing photo file (field name: photo).'}, status=400)

    ok, message = save_employee_photo(employee, uploaded)
    if not ok:
        return JsonResponse({'ok': False, 'error': message or 'Photo upload failed.'}, status=400)

    employee.refresh_from_db()
    userpic_queued = 0
    userpic_message = ''
    try:
        from members.models import GymProfileSettings
        from members.utils.device_access import push_employee_userpic

        gym = GymProfileSettings.load()
        if gym.allow_push_fingerprint:
            userpic_queued = int(push_employee_userpic(employee) or 0)
            if userpic_queued:
                userpic_message = (
                    'Staff photo saved. The small picture on the door check-in '
                    'screen will update when the readers next sync (usually within a minute).'
                )
            else:
                userpic_message = (
                    'Staff photo saved. Could not send the door check-in picture '
                    '(readers offline or push is off).'
                )
        else:
            userpic_message = 'Staff photo saved. Door check-in picture was not sent (door push is off).'
    except Exception:
        userpic_message = 'Staff photo saved. Could not update the door check-in picture.'

    photo_payload = _staff_photo_payload(employee)
    return JsonResponse({
        'ok': True,
        'photo_url': photo_payload['photo_url'],
        'has_photo': photo_payload['has_photo'],
        'photo_version': photo_payload['photo_version'],
        'userpic_queued': userpic_queued,
        'message': userpic_message or 'Staff photo saved.',
        'face_unlock_note': (
            'This does not enroll face unlock. The staff member still needs one face scan '
            'at either door for biometric access. The phone photo only updates their '
            'profile photo and the small picture shown when they check in.'
        ),
        'staff': _serialize_staff_card(employee),
    })
