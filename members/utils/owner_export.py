"""Owner-only, OTP-gated file downloads for reports / sensitive exports."""

from __future__ import annotations

from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone

REPORT_EXPORT_OTP = 'report_export_otp'
REPORT_EXPORT_OTP_TIME = 'report_export_otp_time'
REPORT_EXPORT_AUTHORIZED = 'report_export_authorized'
REPORT_EXPORT_AUTH_TIME = 'report_export_auth_time'
REPORT_EXPORT_NEXT = 'report_export_next'

OTP_TTL_MINUTES = 5
AUTH_TTL_MINUTES = 5


def is_gym_owner_exporter(user) -> bool:
    """
    True for users who may see download UI and start OTP-gated file exports.

    - Gym owners (Django superuser, or RBAC ``Gym Owner``)
    - MacWin developer accounts (OTP codes go to the owner mobile notification bell)

    Desk staff never qualify even with PaymentHistory.export / Member.export.
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    try:
        from gym_manager.brand import is_developer_account

        if is_developer_account(user):
            return True
        if user.is_superuser:
            return True
    except Exception:
        if getattr(user, 'is_superuser', False):
            return True
    try:
        from members.enhanced_permissions import get_user_roles

        return any(getattr(role, 'name', None) == 'Gym Owner' for role in get_user_roles(user))
    except Exception:
        return False


def can_manage_gym_settings(user) -> bool:
    """
    True for users who may see / open owner gym settings UI.

    - Django superuser excluding MacWin developer accounts, or
    - RBAC role ``Gym Owner``, or
    - ``Role.manage`` (Access Control editors)
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if is_gym_owner_exporter(user):
        return True
    try:
        from members.enhanced_permissions import has_model_permission

        return bool(has_model_permission(user, 'Role', 'manage'))
    except Exception:
        return False


def require_gym_settings_manager(user) -> None:
    if not can_manage_gym_settings(user):
        raise PermissionDenied('You do not have permission to manage gym settings.')


def require_owner_exporter(user) -> None:
    if not is_gym_owner_exporter(user):
        raise PermissionDenied('Only gym owners can download reports.')


def owner_export_otp_recipients() -> list[str]:
    """OTP goes to configured owner emails only — never staff inboxes."""
    from gym_manager.brand import admin_emails, excel_otp_emails

    recipients = list(excel_otp_emails() or []) or list(admin_emails() or [])
    return [email for email in recipients if email]


def clear_report_export_otp(request) -> None:
    request.session.pop(REPORT_EXPORT_OTP, None)
    request.session.pop(REPORT_EXPORT_OTP_TIME, None)


def clear_report_export_authorization(request) -> None:
    request.session.pop(REPORT_EXPORT_AUTHORIZED, None)
    request.session.pop(REPORT_EXPORT_AUTH_TIME, None)


def is_report_export_authorized(request) -> bool:
    if not request.session.get(REPORT_EXPORT_AUTHORIZED):
        return False
    auth_time_str = request.session.get(REPORT_EXPORT_AUTH_TIME)
    if not auth_time_str:
        clear_report_export_authorization(request)
        return False
    try:
        auth_time = timezone.datetime.fromisoformat(auth_time_str)
        if timezone.is_naive(auth_time):
            auth_time = timezone.make_aware(auth_time, timezone.get_current_timezone())
    except ValueError:
        clear_report_export_authorization(request)
        return False
    if timezone.now() - auth_time > timedelta(minutes=AUTH_TTL_MINUTES):
        clear_report_export_authorization(request)
        return False
    return True


def mark_report_export_authorized(request) -> None:
    request.session[REPORT_EXPORT_AUTHORIZED] = True
    request.session[REPORT_EXPORT_AUTH_TIME] = timezone.now().isoformat()
    clear_report_export_otp(request)


def safe_export_next_url(raw: str | None, fallback: str = '/') -> str:
    """Allow only same-origin relative paths (block open redirects)."""
    next_url = (raw or '').strip()
    if not next_url.startswith('/') or next_url.startswith('//'):
        return fallback
    return next_url


def gate_owner_otp_file_export(request):
    """
    Owner-only + OTP gate for report file downloads.

    Returns ``None`` when the request may stream the file (consumes one-shot auth).
    Otherwise returns a redirect response to the OTP step.
    """
    require_owner_exporter(request.user)
    if is_report_export_authorized(request):
        # One download per OTP verification.
        clear_report_export_authorization(request)
        return None
    request.session[REPORT_EXPORT_NEXT] = request.get_full_path()
    return redirect('members:report_export_request_otp')
