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
from members.models import Member, MemberMembership, MobileStaffToken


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

    return {
        'photo_url': member_photo_display_url(member, width=400) or '',
        'has_photo': bool(member.has_photo),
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
    return JsonResponse({
        'ok': True,
        'token': token.key,
        'user': {
            'id': user.pk,
            'email': user.email or '',
            'username': user.username,
            'name': (emp.name if emp else '') or user.get_full_name() or user.username,
            'is_superuser': bool(user.is_superuser),
            'job_role': (emp.job_role if emp else '') or '',
            'can_view_members': _can_view_members(user),
            'can_edit_member_photo': _can_edit_member_photo(user),
        },
        'brand': _brand_payload(),
    })


@csrf_exempt
@require_POST
@mobile_login_required
def mobile_logout(request):
    token = getattr(request, 'mobile_token', None)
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
        'user': {
            'id': user.pk,
            'email': user.email or '',
            'username': user.username,
            'name': (emp.name if emp else '') or user.get_full_name() or user.username,
            'is_superuser': bool(user.is_superuser),
            'job_role': (emp.job_role if emp else '') or '',
            'can_view_members': _can_view_members(user),
            'can_edit_member_photo': _can_edit_member_photo(user),
        },
        'brand': _brand_payload(),
        'photos_enabled': bool(member_photos_enabled() and cloudinary_configured()),
    })


@csrf_exempt
@require_GET
@mobile_login_required
def mobile_member_search(request):
    if not _can_view_members(request.user):
        return JsonResponse({'ok': False, 'error': 'You do not have permission to view members.'}, status=403)

    from .filters import filter_member_search

    q = (request.GET.get('q') or request.GET.get('search') or '').strip()
    if len(q) < 2:
        return JsonResponse({'ok': True, 'results': [], 'q': q})

    limit = 20
    try:
        limit = min(max(int(request.GET.get('limit') or 20), 1), 40)
    except (TypeError, ValueError):
        limit = 20

    qs = filter_member_search(Member.objects.all(), 'search', q)
    qs = qs.prefetch_related(
        Prefetch(
            'memberships',
            queryset=MemberMembership.objects.select_related('package').order_by(
                '-end_date', '-id'
            ),
        )
    ).order_by('name')[:limit]

    results = [_serialize_member_card(m) for m in qs]
    return JsonResponse({'ok': True, 'results': results, 'q': q})


@csrf_exempt
@require_GET
@mobile_login_required
def mobile_member_detail(request, pk: int):
    if not _can_view_members(request.user):
        return JsonResponse({'ok': False, 'error': 'You do not have permission to view members.'}, status=403)

    member = get_object_or_404(
        Member.objects.prefetch_related(
            Prefetch(
                'memberships',
                queryset=MemberMembership.objects.select_related('package').order_by(
                    '-end_date', '-id'
                ),
            )
        ),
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
        member_photo_display_url,
        member_photos_enabled,
        save_member_photo_from_upload,
    )

    if not member_photos_enabled() or not cloudinary_configured():
        return JsonResponse(
            {'ok': False, 'error': 'Member photos are not enabled on this server.'},
            status=503,
        )

    member = get_object_or_404(Member, pk=pk)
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
                userpic_message = 'Portrait queued to door readers.'
            else:
                userpic_message = (
                    'Photo saved. Door portrait was not queued '
                    '(push may be off, or devices inactive).'
                )
        else:
            userpic_message = (
                'Photo saved. Door portrait push skipped '
                '(push fingerprint off or member has no door PIN).'
            )
    except Exception:
        userpic_message = 'Photo saved. Door portrait push failed; try again from desk if needed.'

    return JsonResponse({
        'ok': True,
        'photo_url': member_photo_display_url(member, width=400) or '',
        'has_photo': bool(member.has_photo),
        'userpic_queued': userpic_queued,
        'message': userpic_message or 'Photo saved.',
        'face_unlock_note': (
            'Face unlock still needs one scan at either door reader. '
            'This photo is the profile portrait shown on the reader verify screen.'
        ),
    })
