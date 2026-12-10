"""Auth helpers for the staff member-photo mobile API."""
from __future__ import annotations

from functools import wraps
from typing import Optional

from django.contrib.auth import authenticate, get_user_model
from django.http import JsonResponse
from django.utils import timezone

from members.models import Employee, MobileStaffToken

User = get_user_model()


def resolve_login_username(email_or_username: str) -> str:
    """Mirror web CustomLoginForm: email → username when possible."""
    raw = (email_or_username or '').strip()
    if not raw:
        return ''
    if '@' in raw:
        try:
            return User.objects.get(email__iexact=raw).username
        except (User.DoesNotExist, User.MultipleObjectsReturned):
            return raw
    return raw


def authenticate_staff(email_or_username: str, password: str, request=None):
    """
    Authenticate desk staff / owners for the mobile APK.
    Returns (user, error_message). On success error_message is None.
    """
    username = resolve_login_username(email_or_username)
    if not username or not password:
        return None, 'Email and password are required.'

    user = authenticate(request, username=username, password=password)
    if user is None:
        from members.utils.employee_login import LOGIN_OFF_MESSAGE, login_turned_off
        if login_turned_off(username, password):
            return None, LOGIN_OFF_MESSAGE
        return None, 'Invalid email or password.'
    if not user.is_active:
        return None, 'This account is inactive.'

    # Desk access: staff or superuser only (same gate as web login)
    if not (user.is_staff or user.is_superuser):
        return None, 'Your account is not configured for access. Please contact your Gym Owner.'

    # Linked employee must be active when present (inactive staff cannot sign in)
    emp = employee_for_user(user)
    if emp is not None and not emp.is_active and not user.is_superuser:
        return None, 'Your staff account is inactive. Ask the Gym Owner to Activate you.'

    return user, None


def employee_for_user(user) -> Optional[Employee]:
    if user is None:
        return None
    try:
        return user.employee_profile
    except Employee.DoesNotExist:
        return None
    except Exception:
        return getattr(user, 'employee_profile', None)


def parse_bearer_token(request) -> Optional[str]:
    auth = (request.META.get('HTTP_AUTHORIZATION') or '').strip()
    if not auth:
        return None
    parts = auth.split(None, 1)
    if len(parts) != 2:
        return None
    scheme, token = parts[0], parts[1].strip()
    if scheme.lower() != 'bearer' or not token:
        return None
    return token


def user_from_bearer(request):
    """Return (user, token_row) or (None, None) for invalid/revoked tokens."""
    key = parse_bearer_token(request)
    if not key:
        return None, None
    try:
        row = MobileStaffToken.objects.select_related('user').get(
            key=key, revoked_at__isnull=True
        )
    except MobileStaffToken.DoesNotExist:
        return None, None
    user = row.user
    if not user.is_active:
        return None, None
    if not (user.is_staff or user.is_superuser):
        return None, None
    emp = employee_for_user(user)
    if emp is not None and not emp.is_active and not user.is_superuser:
        return None, None
    MobileStaffToken.objects.filter(pk=row.pk).update(last_used_at=timezone.now())
    return user, row


def mobile_login_required(view_func):
    """Decorator: require valid MobileStaffToken Bearer auth."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        user, token = user_from_bearer(request)
        if user is None:
            return JsonResponse({'ok': False, 'error': 'Authentication required.'}, status=401)
        request.user = user
        request.mobile_token = token
        return view_func(request, *args, **kwargs)

    return _wrapped
