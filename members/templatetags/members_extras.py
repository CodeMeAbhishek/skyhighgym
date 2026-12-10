"""
Template tags for permission checking and role-based access control.
"""
from django import template
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import date
from members.enhanced_permissions import (
    can_new_member_sale as _can_new_member_sale,
    can_renew_member_sale as _can_renew_member_sale,
    get_user_roles,
    has_model_permission,
)

register = template.Library()


@register.filter
def member_photo_url(member, width=400):
    """Signed Cloudinary display URL for a member photo."""
    from members.utils.member_photos import member_photo_display_url
    try:
        w = int(width)
    except (TypeError, ValueError):
        w = 400
    # Do not pass `square=` — frozen EXE may load an older member_photos from PYZ
    # while templatetags come from --add-data. CSS object-fit handles circular crop.
    return member_photo_display_url(member, width=w)


@register.filter
def calculate_age(dob):
    """Calculate age from date of birth."""
    if not dob:
        return None

    today = timezone.now().date()
    if isinstance(dob, date):
        years = today.year - dob.year
        # Adjust if birthday hasn't occurred this year
        if today.month < dob.month or (today.month == dob.month and today.day < dob.day):
            years -= 1
        return f"{years} years"
    return None


@register.filter
def remaining_days(end_date):
    """Calculate remaining days until end date."""
    if not end_date:
        return None
    
    today = timezone.now().date()
    if isinstance(end_date, date):
        delta = end_date - today
        days = delta.days
        
        if days > 0:
            return f"{days} day{'s' if days != 1 else ''}"
        elif days == 0:
            return "Expires today"
        else:
            return f"Expired {abs(days)} day{'s' if abs(days) != 1 else ''} ago"
    else:
        return "Invalid date"


@register.filter
def get_payment_for_program(member, program):
    """Latest sale/upgrade payment for a membership period (unused legacy filter)."""
    if not member or not program:
        return None
    from members.templatetags.payment_tags import latest_sale_payment_for_period

    payment = latest_sale_payment_for_period(program)
    if payment:
        return payment

    # Fallback: date-range match when period FK was never set (legacy rows).
    payment_type = 'GYM' if program.membership_type == 'Gym' else 'PP'
    return (
        member.payments.filter(
            payment_type=payment_type,
            payment_date__gte=program.start_date,
            payment_date__lte=program.end_date,
            refers_to__isnull=True,
            clears_payment__isnull=True,
        )
        .order_by('-payment_date', '-pk')
        .first()
    )


@register.filter
def has_audit_permission(user):
    """Check if user has any audit-related permissions."""
    if not user.is_authenticated:
        return False
    return (
        has_model_permission(user, 'AuditLog', 'view')
        or has_model_permission(user, 'Role', 'manage')
        or has_model_permission(user, 'UserRole', 'manage')
    )


@register.simple_tag
def has_permission(user, model_name, action):
    """Check if user has specific permission for a model and action."""
    return has_model_permission(user, model_name, action)


@register.simple_tag
def can_new_member_sale(user):
    """True when user may open new-member sale / Create a sale CTAs."""
    return _can_new_member_sale(user)


@register.simple_tag
def can_renew_member_sale(user):
    """True when user may renew / resale from membership CTAs."""
    return _can_renew_member_sale(user)


@register.simple_tag
def can_owner_export(user):
    """True only for gym owners — download UI / OTP-gated exports."""
    from members.utils.owner_export import is_gym_owner_exporter

    return is_gym_owner_exporter(user)


@register.simple_tag
def can_manage_gym_settings(user):
    """True for gym owners / Role.manage — owner-only settings UI."""
    from members.utils.owner_export import can_manage_gym_settings as _can

    return _can(user)


@register.simple_tag
def gym_config_allows(user, flag):
    """True when Configuration allows this user the named desk operation."""
    from members.utils.gym_config import gym_config_allows as _allows

    return _allows(user, flag)


@register.filter
def user_roles(user):
    """Get all roles for a user."""
    if not user.is_authenticated:
        return []
    
    return get_user_roles(user)


@register.filter
def has_role(user, role_name):
    """Check if user has a specific role."""
    if not user.is_authenticated:
        return False
    
    user_roles = get_user_roles(user)
    return any(role.name == role_name for role in user_roles)


@register.filter
def to_json(value):
    """Convert Python object to JSON string for JavaScript."""
    import json
    return json.dumps(value)


@register.filter
def client_friendly(message):
    """Sanitize flash messages so technical JSON/exception text never reaches the UI."""
    from members.utils.client_messages import client_safe_error, looks_technical

    text = str(message or '').strip()
    if not text:
        return text
    if looks_technical(text) or text.startswith('Please fix the highlighted fields:'):
        return client_safe_error(
            None,
            fallback='Please check the highlighted fields and try again.',
        )
    return text


@register.filter(name='linkify_urls')
def linkify_urls(text):
    """
    Escape SMS/report body text and turn http(s) URLs into clickable links
    (new tab). Used on SMS Report Message column.
    """
    import re
    from django.utils.html import escape
    from django.utils.safestring import mark_safe

    raw = str(text or '')
    if not raw:
        return ''
    escaped = escape(raw)
    # Match after escape — URLs are ASCII-safe; trailing punctuation trimmed lightly
    pattern = re.compile(
        r'(https?://[^\s<>&\"]+)',
        re.IGNORECASE,
    )

    def _repl(match):
        url = match.group(1)
        # Strip common trailing punctuation that is not part of the URL
        trail = ''
        while url and url[-1] in '.,;:)]}>\'\"':
            trail = url[-1] + trail
            url = url[:-1]
        if not url:
            return match.group(0)
        return (
            f'<a href="{url}" target="_blank" rel="noopener noreferrer">{url}</a>{trail}'
        )

    return mark_safe(pattern.sub(_repl, escaped))


@register.filter
def friendly_permissions(permissions):
    """
    Turn role.permissions JSON into client-friendly groups for display.
    Returns: [{'title': 'Members', 'items': [{'label': 'View', 'allowed': True}, ...]}, ...]
    """
    if not permissions or not isinstance(permissions, dict):
        return []

    area_titles = {
        'Member': 'Members',
        'PaymentHistory': 'Payments',
        'MemberMembership': 'Memberships',
        'MemberPlan': 'Member Plans',
        'Lead': 'CRM / Leads',
        'AuditLog': 'Audit & Security',
        'ActivityLog': 'Activity Logs',
        'Role': 'Access Levels',
        'UserRole': 'User Access',
    }
    action_labels = {
        'view': 'View',
        'add': 'Add',
        'change': 'Edit',
        'delete': 'Delete',
        'export': 'Export / download',
        'audit': 'View audit details',
        'manage': 'Manage',
        'refund': 'Process refunds',
        'invoice': 'Create invoices',
        'convert': 'Convert membership type',
        'renew': 'Renew memberships',
        'edit_profile': 'Edit member profiles',
        'change_reg_no': 'Change registration number',
        'generate': 'Generate AI plans',
        'email': 'Email plan PDF',
        'bulk_email': 'Send bulk BCC email',
    }

    groups = []
    for model_key, actions in permissions.items():
        if not isinstance(actions, dict):
            continue
        title = area_titles.get(model_key, model_key)
        items = []
        for action, allowed in actions.items():
            label = action_labels.get(action, action.replace('_', ' ').title())
            items.append({
                'label': label,
                'allowed': bool(allowed),
            })
        items.sort(key=lambda x: (not x['allowed'], x['label']))
        groups.append({'title': title, 'items': items})

    groups.sort(key=lambda g: g['title'])
    return groups


@register.filter
def display_username(user):
    """Username for UI; never surface developer accounts as themselves."""
    if not user:
        return 'System'
    try:
        from gym_manager.brand import is_developer_account
        if is_developer_account(user):
            return 'System'
    except Exception:
        pass
    return getattr(user, 'username', None) or 'System'
