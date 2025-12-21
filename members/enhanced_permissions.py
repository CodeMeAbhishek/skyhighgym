"""
Enhanced permission system with role-based access control.
"""
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone

from .models import Role, UserRole, PermissionMatrix


def get_user_roles(user):
    """
    Get all active roles for a user.
    
    Args:
        user: User instance
        
    Returns:
        QuerySet: Active roles for the user
    """
    if not user.is_authenticated:
        return Role.objects.none()
    
    return Role.objects.filter(
        userrole__user=user,
        userrole__is_active=True,
        is_active=True
    ).filter(
        models.Q(userrole__expires_at__isnull=True) | 
        models.Q(userrole__expires_at__gt=timezone.now())
    )


def has_model_permission(user, model, action):
    """
    Check if user has permission for specific model action.
    
    Args:
        user: User instance
        model: Model class or model name
        action: Permission to check ('view', 'add', 'change', 'delete', 'export', 'audit')
        
    Returns:
        bool: True if user has permission
    """
    if not user.is_authenticated:
        return False
    
    # Superusers have all permissions
    if user.is_superuser:
        return True
    
    # Get model name
    if isinstance(model, type) and issubclass(model, models.Model):
        model_name = model.__name__
    else:
        model_name = str(model)
    
    # Get user roles
    user_roles = get_user_roles(user)
    if not user_roles.exists():
        return False
    
    # Check permission matrix
    permission_matrix = PermissionMatrix.objects.filter(
        role__in=user_roles,
        model_name=model_name
    )
    
    # Preferred: use PermissionMatrix rows when present
    if permission_matrix.exists():
        permission_field = f"can_{action}"
        return permission_matrix.filter(**{permission_field: True}).exists()
    
    # Fallback: aggregate from Role.permissions JSON when matrix rows are absent
    for role in user_roles:
        perms = (role.permissions or {}).get(model_name, {})
        if perms.get(action, False):
            return True
    return False


def has_field_permission(user, model, field, action):
    """
    Check if user has permission for specific field access.
    
    Args:
        user: User instance
        model: Model class or model name
        field: Field name
        action: Permission to check ('view', 'edit')
        
    Returns:
        bool: True if user has permission
    """
    if not user.is_authenticated:
        return False
    
    if user.is_superuser:
        return True
    
    # Get model name
    if isinstance(model, type) and issubclass(model, models.Model):
        model_name = model.__name__
    else:
        model_name = str(model)
    
    # Get user roles
    user_roles = get_user_roles(user)
    if not user_roles.exists():
        return False
    
    # Check field-level permissions
    permission_matrix = PermissionMatrix.objects.filter(
        role__in=user_roles,
        model_name=model_name
    )
    
    for matrix in permission_matrix:
        field_permissions = matrix.field_permissions or {}
        field_perm = field_permissions.get(field, {})
        if field_perm.get(action, True):  # Default to True if not specified
            return True
    
    return False


def has_data_permission(user, obj, action):
    """
    Check if user can perform action on specific object instance.
    
    Args:
        user: User instance
        obj: Model instance
        action: Permission to check ('view', 'change', 'delete')
        
    Returns:
        bool: True if user has permission
    """
    if not user.is_authenticated:
        return False
    
    if user.is_superuser:
        return True
    
    # Check basic model permission first
    if not has_model_permission(user, obj.__class__, action):
        return False
    
    # Add object-level permission logic here if needed
    # For example, users can only edit their own data, etc.
    
    return True


def require_permission(model, action, field=None):
    """
    Decorator to require specific permission for view functions.
    
    Args:
        model: Model class or model name
        action: Permission to check
        field: Optional field name for field-level permissions
    """
    def decorator(view_func):
        def wrapper(request, *args, **kwargs):
            # Check model permission
            if not has_model_permission(request.user, model, action):
                raise PermissionDenied(f"You don't have permission to {action} {model}")
            
            # Check field permission if specified
            if field and not has_field_permission(request.user, model, field, action):
                raise PermissionDenied(f"You don't have permission to {action} {field} in {model}")
            
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator


def get_user_permissions(user):
    """
    Get all permissions for a user across all roles.
    
    Args:
        user: User instance
        
    Returns:
        dict: Dictionary of permissions by model
    """
    if not user.is_authenticated:
        return {}
    
    if user.is_superuser:
        # Superusers have all permissions
        return {
            'is_superuser': True,
            'permissions': {}
        }
    
    user_roles = get_user_roles(user)
    permissions = {}
    
    for role in user_roles:
        role_permissions = role.permissions or {}
        for model_name, model_perms in role_permissions.items():
            if model_name not in permissions:
                permissions[model_name] = {}
            
            for perm, value in model_perms.items():
                permissions[model_name][perm] = permissions[model_name].get(perm, False) or value
    
    return {
        'is_superuser': False,
        'permissions': permissions
    }


def create_default_roles():
    """
    Create default roles for the system.
    """
    roles_data = [
        {
            'name': 'Admin',
            'description': 'Full system access',
            'permissions': {
                'Member': {'view': True, 'add': True, 'change': True, 'delete': True, 'export': True, 'audit': True},
                'PaymentHistory': {'view': True, 'add': True, 'change': True, 'delete': True, 'export': True, 'audit': True},
                'MemberMembership': {'view': True, 'add': True, 'change': True, 'delete': True, 'export': True, 'audit': True},
                'AuditLog': {'view': True, 'export': True},
                'ActivityLog': {'view': True, 'export': True},
                'Role': {'manage': True},
                'UserRole': {'manage': True},
            }
        },
        {
            'name': 'Staff',
            'description': 'Staff access with limited permissions',
            'permissions': {
                'Member': {'view': True, 'add': True, 'change': True, 'delete': False, 'export': True, 'audit': False},
                'PaymentHistory': {'view': True, 'add': True, 'change': True, 'delete': False, 'export': True, 'audit': False},
                'MemberMembership': {'view': True, 'add': True, 'change': True, 'delete': False, 'export': True, 'audit': False},
            }
        },
        {
            'name': 'Viewer',
            'description': 'Read-only access',
            'permissions': {
                'Member': {'view': True, 'add': False, 'change': False, 'delete': False, 'export': False, 'audit': False},
                'PaymentHistory': {'view': True, 'add': False, 'change': False, 'delete': False, 'export': False, 'audit': False},
                'MemberMembership': {'view': True, 'add': False, 'change': False, 'delete': False, 'export': False, 'audit': False},
            }
        }
    ]
    
    for role_data in roles_data:
        role, created = Role.objects.get_or_create(
            name=role_data['name'],
            defaults={
                'description': role_data['description'],
                'permissions': role_data['permissions']
            }
        )
        if created:
            print(f"Created role: {role.name}")
        else:
            print(f"Role already exists: {role.name}")


def assign_role_to_user(user, role_name, assigned_by=None, expires_at=None):
    """
    Assign a role to a user.
    
    Args:
        user: User instance
        role_name: Name of the role
        assigned_by: User who assigned the role
        expires_at: When the role assignment expires
    """
    try:
        role = Role.objects.get(name=role_name)
        user_role, created = UserRole.objects.get_or_create(
            user=user,
            role=role,
            defaults={
                'assigned_by': assigned_by,
                'expires_at': expires_at
            }
        )
        return user_role, created
    except Role.DoesNotExist:
        raise ValueError(f"Role '{role_name}' does not exist")


def remove_role_from_user(user, role_name):
    """
    Remove a role from a user.
    
    Args:
        user: User instance
        role_name: Name of the role to remove
    """
    try:
        role = Role.objects.get(name=role_name)
        UserRole.objects.filter(user=user, role=role).delete()
        return True
    except Role.DoesNotExist:
        raise ValueError(f"Role '{role_name}' does not exist")
