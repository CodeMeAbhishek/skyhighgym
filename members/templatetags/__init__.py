"""
Template tags for permission checking and role-based access control.
"""
from django import template
from django.contrib.auth.models import User
from members.enhanced_permissions import get_user_roles, has_model_permission

register = template.Library()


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


@register.filter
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