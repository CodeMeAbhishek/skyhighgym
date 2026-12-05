"""
Member email soft-validation (open-source) and optional OTP verification.
"""

from __future__ import annotations

import logging
import random

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from gym_manager.brand import gym_name
from members.enhanced_permissions import has_model_permission
from members.models import SecuritySettings
from members.utils.email_validation import check_email_address
from members.utils.mail import client_from_email, send_client_mail

logger = logging.getLogger(__name__)

OTP_TTL_MINUTES = 10
SESSION_OTP = 'member_email_otp'
SESSION_OTP_TIME = 'member_email_otp_time'
SESSION_OTP_EMAIL = 'member_email_otp_address'
SESSION_VERIFIED_EMAIL = 'member_email_verified_address'
SESSION_VERIFIED_AT = 'member_email_verified_at'


def _can_edit_members(user):
    return (
        has_model_permission(user, 'Member', 'add')
        or has_model_permission(user, 'Member', 'change')
        or has_model_permission(user, 'Member', 'edit_profile')
    )


def _can_manage_security(user):
    from members.utils.owner_export import can_manage_gym_settings

    return can_manage_gym_settings(user)


def member_email_otp_enabled():
    return bool(SecuritySettings.load().member_email_otp_enabled)


def session_email_is_verified(request, email: str) -> bool:
    email = (email or '').strip().lower()
    if not email:
        return False
    verified = (request.session.get(SESSION_VERIFIED_EMAIL) or '').strip().lower()
    if verified != email:
        return False
    verified_at = request.session.get(SESSION_VERIFIED_AT)
    if not verified_at:
        return False
    try:
        when = timezone.datetime.fromisoformat(verified_at)
        if timezone.is_naive(when):
            when = timezone.make_aware(when, timezone.get_current_timezone())
    except (TypeError, ValueError):
        return False
    return timezone.now() - when <= timezone.timedelta(hours=2)


def mark_session_email_verified(request, email: str):
    request.session[SESSION_VERIFIED_EMAIL] = (email or '').strip().lower()
    request.session[SESSION_VERIFIED_AT] = timezone.now().isoformat()
    for key in (SESSION_OTP, SESSION_OTP_TIME, SESSION_OTP_EMAIL):
        request.session.pop(key, None)


def clear_member_email_otp_session(request):
    for key in (
        SESSION_OTP,
        SESSION_OTP_TIME,
        SESSION_OTP_EMAIL,
        SESSION_VERIFIED_EMAIL,
        SESSION_VERIFIED_AT,
    ):
        request.session.pop(key, None)


@login_required
@require_GET
def validate_member_email(request):
    """AJAX: open-source format + MX check for member email field."""
    if not _can_edit_members(request.user):
        return JsonResponse({'ok': False, 'message': 'Permission denied.'}, status=403)

    email = (request.GET.get('email') or '').strip()
    result = check_email_address(email, check_deliverability=True)
    otp_on = member_email_otp_enabled()
    verified = session_email_is_verified(request, result.normalized) if result.ok and result.normalized else False

    return JsonResponse({
        'ok': result.ok,
        'status': result.status,
        'message': result.message,
        'normalized': result.normalized,
        'has_mx': result.has_mx,
        'otp_enabled': otp_on,
        'otp_verified': verified,
    })


@login_required
@require_POST
def send_member_email_otp(request):
    """Send a 6-digit OTP to the member email (only when feature is enabled)."""
    if not _can_edit_members(request.user):
        return JsonResponse({'ok': False, 'message': 'Permission denied.'}, status=403)
    if not member_email_otp_enabled():
        return JsonResponse({
            'ok': False,
            'message': 'Email confirmation codes are turned off. Enable them in Security Settings.',
        }, status=400)

    email = (request.POST.get('email') or '').strip()
    result = check_email_address(email, check_deliverability=True)
    if not result.ok or not result.normalized:
        return JsonResponse({
            'ok': False,
            'message': result.message or 'Enter a valid email before sending a code.',
        }, status=400)

    otp = str(random.randint(100000, 999999))
    request.session[SESSION_OTP] = otp
    request.session[SESSION_OTP_TIME] = timezone.now().isoformat()
    request.session[SESSION_OTP_EMAIL] = result.normalized
    # New OTP invalidates any prior verification for a different address
    if (request.session.get(SESSION_VERIFIED_EMAIL) or '').lower() != result.normalized.lower():
        request.session.pop(SESSION_VERIFIED_EMAIL, None)
        request.session.pop(SESSION_VERIFIED_AT, None)

    from_addr = client_from_email() or '(gym email not configured)'
    try:
        send_client_mail(
            subject=f'{gym_name()} — Email confirmation code',
            message=(
                f'Your confirmation code is: {otp}\n\n'
                f'This code confirms that this email address can receive mail.\n'
                f'It expires in {OTP_TTL_MINUTES} minutes.\n'
                f'If you did not expect this, you can ignore this message.\n'
            ),
            recipient_list=[result.normalized],
        )
    except Exception as exc:
        logger.exception('Failed to send member email OTP: %s', exc)
        return JsonResponse({
            'ok': False,
            'message': (
                'Could not send the code. Check that your gym invoice email '
                'is set up correctly, then try again.'
            ),
        }, status=500)

    return JsonResponse({
        'ok': True,
        'message': (
            f'Code sent to {result.normalized} '
            f'(from {from_addr}). Enter it below.'
        ),
        'normalized': result.normalized,
        'from_email': from_addr,
        'expires_minutes': OTP_TTL_MINUTES,
    })


@login_required
@require_POST
def verify_member_email_otp(request):
    """Verify OTP entered on the member form."""
    if not _can_edit_members(request.user):
        return JsonResponse({'ok': False, 'message': 'Permission denied.'}, status=403)
    if not member_email_otp_enabled():
        return JsonResponse({
            'ok': False,
            'message': 'Email confirmation codes are turned off.',
        }, status=400)

    email = (request.POST.get('email') or '').strip().lower()
    entered = (request.POST.get('otp') or '').strip()
    session_otp = request.session.get(SESSION_OTP)
    otp_time_str = request.session.get(SESSION_OTP_TIME)
    session_email = (request.session.get(SESSION_OTP_EMAIL) or '').strip().lower()

    if not session_otp or not otp_time_str or not session_email:
        return JsonResponse({
            'ok': False,
            'message': 'No code waiting. Send a new code first.',
        }, status=400)

    if email != session_email:
        return JsonResponse({
            'ok': False,
            'message': 'The email changed after the code was sent. Send a new code.',
        }, status=400)

    try:
        otp_time = timezone.datetime.fromisoformat(otp_time_str)
        if timezone.is_naive(otp_time):
            otp_time = timezone.make_aware(otp_time, timezone.get_current_timezone())
    except (TypeError, ValueError):
        return JsonResponse({'ok': False, 'message': 'Something went wrong. Send a new code.'}, status=400)

    if timezone.now() - otp_time > timezone.timedelta(minutes=OTP_TTL_MINUTES):
        return JsonResponse({'ok': False, 'message': 'That code has expired. Send a new one.'}, status=400)

    if entered != session_otp:
        return JsonResponse({'ok': False, 'message': 'Incorrect code. Try again.'}, status=400)

    mark_session_email_verified(request, session_email)
    return JsonResponse({
        'ok': True,
        'message': 'Email confirmed. You can save the member.',
        'normalized': session_email,
        'otp_verified': True,
    })


@login_required
@require_http_methods(['GET', 'POST'])
def security_settings(request):
    """Enable/disable optional member email OTP (Audit & Security / Profile)."""
    if not _can_manage_security(request.user):
        raise PermissionDenied('You do not have permission to manage security settings.')

    settings_obj = SecuritySettings.load()

    if request.method == 'POST':
        enabled = request.POST.get('member_email_otp_enabled') in ('1', 'on', 'true', 'yes')
        settings_obj.member_email_otp_enabled = enabled
        settings_obj.save(update_fields=['member_email_otp_enabled', 'updated_at'])
        if not enabled:
            clear_member_email_otp_session(request)
        messages.success(
            request,
            'Email confirmation codes are now '
            + ('on.' if enabled else 'off. The form will still check that emails look valid.'),
        )
        next_url = (request.POST.get('next') or '').strip()
        if next_url.startswith('/'):
            return redirect(next_url)
        return redirect('members:security_settings')

    return render(request, 'members/security_settings.html', {
        'security': settings_obj,
    })
