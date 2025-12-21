"""
Template tags for permission checking and role-based access control.
"""
from django import template
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import date
from members.enhanced_permissions import get_user_roles, has_model_permission

register = template.Library()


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
    """Get the payment associated with a specific program."""
    if not member or not program:
        return None
    
    # Try to find payment by payment_type and period
    payment_type = 'GYM' if program.membership_type == 'Gym' else 'PP'
    
    # First try to find payment linked to this specific period
    payment = member.payments.filter(
        payment_type=payment_type,
        period=program
    ).first()
    
    if payment:
        return payment
    
    # If no payment linked to period, try to find by date range
    payment = member.payments.filter(
        payment_type=payment_type,
        payment_date__gte=program.start_date,
        payment_date__lte=program.end_date
    ).first()
    
    return payment


@register.filter
def has_audit_permission(user):
    """Check if user has any audit-related permissions."""
    if not user.is_authenticated:
        return False
    
    if user.is_superuser:
        return True
    
    # Check if user has audit permissions in any of their roles
    user_roles = get_user_roles(user)
    for role in user_roles:
        permissions = role.permissions or {}
        # Check for audit permissions
        if permissions.get('AuditLog', {}).get('view', False):
            return True
        if permissions.get('Role', {}).get('manage', False):
            return True
        if permissions.get('UserRole', {}).get('manage', False):
            return True
    
    return False


@register.simple_tag
def has_permission(user, model_name, action):
    """Check if user has specific permission for a model and action."""
    if not user.is_authenticated:
        return False
    
    if user.is_superuser:
        return True
    
    return has_model_permission(user, model_name, action)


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
    
    if user.is_superuser:
        return True
    
    user_roles = get_user_roles(user)
    return any(role.name == role_name for role in user_roles)


@register.filter
def to_json(value):
    """Convert Python object to JSON string for JavaScript."""
    import json
    return json.dumps(value)
