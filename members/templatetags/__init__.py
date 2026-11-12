"""
Template tags for permission checking and role-based access control.
Prefer loading members_extras in templates; this module mirrors the same rules.
"""
from django import template
from members.enhanced_permissions import get_user_roles, has_model_permission

register = template.Library()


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


@register.filter
def has_permission(user, model_name, action):
    """Check if user has specific permission for a model and action."""
    if not user.is_authenticated:
        return False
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
    user_roles_qs = get_user_roles(user)
    return any(role.name == role_name for role in user_roles_qs)
