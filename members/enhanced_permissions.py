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

    Results are cached on the user for the request lifetime so template
    ``has_permission`` tags (often called dozens of times) do not re-hit Postgres.
    """
    if not user.is_authenticated:
        return Role.objects.none()

    cached = getattr(user, '_vfg_roles_cache', None)
    if cached is not None:
        return cached

    roles = list(
        Role.objects.filter(
            userrole__user=user,
            userrole__is_active=True,
            is_active=True,
        )
        .filter(
            models.Q(userrole__expires_at__isnull=True)
            | models.Q(userrole__expires_at__gt=timezone.now())
        )
        .distinct()
    )
    user._vfg_roles_cache = roles
    return roles


# Actions stored as PermissionMatrix.can_* columns
MATRIX_ACTIONS = frozenset({'view', 'add', 'change', 'delete', 'export', 'audit'})
# Granular UI checkboxes; if the key is missing on older roles, fall back to parent action
EXTENDED_FALLBACK = {
    'renew': 'change',
    'edit_profile': 'change',
    'refund': 'change',
    'invoice': 'view',
    'convert': 'change',
    'manage': 'change',
    'generate': 'add',
    'email': 'view',
    'bulk_email': 'export',
    'mark': 'change',
    'discount': 'change',   # apply manual discount / coupon on payment; falls back to PaymentHistory.change
    'split_payment': 'add',  # record a payment across multiple modes; falls back to PaymentHistory.add
    'collect_dues': 'add',   # clear rem / balance payments; falls back to PaymentHistory.add
    # Membership money ops (fall back to MemberMembership.change)
    'upgrade': 'change',
    'transfer': 'change',
    'freeze': 'change',
    'addon': 'change',
    # CRM / GymOWl desk verbs (fall back to Lead change/add until matrix UI ships)
    'sale': 'change',
    'schedule_followup': 'change',
    'followup_done': 'change',
    'followup_response': 'change',
    'bulk_assign': 'change',
    'send_sms': 'change',
}


def has_model_permission(user, model, action):
    """
    Check if user has permission for specific model action.
    
    Args:
        user: User instance
        model: Model class or model name
        action: Permission to check ('view', 'add', 'change', 'delete', 'export',
                'audit', 'renew', 'edit_profile', 'refund', 'invoice', 'convert', 'manage')
        
    Returns:
        bool: True if user has permission
    """
    if not user.is_authenticated:
        return False

    # Get model name
    if isinstance(model, type) and issubclass(model, models.Model):
        model_name = model.__name__
    else:
        model_name = str(model)

    # Per-request memo — Members list calls this many times in the template loop
    perm_cache = getattr(user, '_vfg_perm_cache', None)
    if perm_cache is None:
        perm_cache = {}
        user._vfg_perm_cache = perm_cache
    cache_key = (model_name, action)
    if cache_key in perm_cache:
        return perm_cache[cache_key]

    def _store(value: bool) -> bool:
        perm_cache[cache_key] = value
        return value

    # Gym Admin superusers keep full access. Developer accounts always use Access Levels.
    if user.is_superuser:
        try:
            from gym_manager.brand import is_developer_account
            if not is_developer_account(user):
                return _store(True)
        except Exception:
            return _store(True)

    # Get user roles (list, request-cached)
    user_roles = get_user_roles(user)
    if not user_roles:
        return _store(False)

    allowed_by_json = False
    denied_explicitly = False
    model_in_any_role_json = False
    for role in user_roles:
        role_perms = role.permissions or {}
        if model_name in role_perms:
            model_in_any_role_json = True
        perms = role_perms.get(model_name) or {}
        if action in perms:
            if perms.get(action):
                allowed_by_json = True
            else:
                denied_explicitly = True
        elif (
            action in EXTENDED_FALLBACK
            and EXTENDED_FALLBACK[action] in perms
            and not (model_name == 'AttendanceRecord' and action == 'send_sms')
        ):
            # Attendance follow-up SMS is an explicit Access Control tick.
            # It must not inherit AttendanceRecord.change.
            if perms.get(EXTENDED_FALLBACK[action]):
                allowed_by_json = True

    if allowed_by_json:
        return _store(True)
    # Explicit checkbox False must win over PermissionMatrix leftovers
    if denied_explicitly:
        return _store(False)

    # If any assigned role declares this model in Role.permissions JSON, that
    # JSON is the sole source of truth — do not resurrect grants from legacy
    # PermissionMatrix rows (Access Control writes JSON).
    if model_in_any_role_json:
        return _store(False)

    permission_matrix = PermissionMatrix.objects.filter(
        role__in=user_roles,
        model_name=model_name,
    )

    if permission_matrix.exists() and action in MATRIX_ACTIONS:
        return _store(permission_matrix.filter(**{f'can_{action}': True}).exists())

    # Role/UserRole "manage" is stored as can_change on the matrix
    if permission_matrix.exists() and action == 'manage':
        return _store(permission_matrix.filter(can_change=True).exists())

    # Legacy roles: no model key in JSON → inherit from matrix parent
    if (
        permission_matrix.exists()
        and action in EXTENDED_FALLBACK
        and not (model_name == 'AttendanceRecord' and action == 'send_sms')
    ):
        parent = EXTENDED_FALLBACK[action]
        if parent in MATRIX_ACTIONS:
            return _store(permission_matrix.filter(**{f'can_{parent}': True}).exists())

    return _store(False)


def can_new_member_sale(user) -> bool:
    """New member sale: Member.add and MemberMembership.add (UI + server SSOT)."""
    return (
        has_model_permission(user, 'Member', 'add')
        and has_model_permission(user, 'MemberMembership', 'add')
    )


def can_renew_member_sale(user) -> bool:
    """Renew / resale: Member.renew and MemberMembership.add (UI + server SSOT)."""
    return (
        has_model_permission(user, 'Member', 'renew')
        and has_model_permission(user, 'MemberMembership', 'add')
    )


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

    # Gym Admin superusers keep full access. Developer accounts use Access Levels.
    if user.is_superuser:
        try:
            from gym_manager.brand import is_developer_account
            if not is_developer_account(user):
                return True
        except Exception:
            return True
    
    # Get model name
    if isinstance(model, type) and issubclass(model, models.Model):
        model_name = model.__name__
    else:
        model_name = str(model)
    
    # Get user roles (list, request-cached)
    user_roles = get_user_roles(user)
    if not user_roles:
        return False

    # Check field-level permissions
    permission_matrix = PermissionMatrix.objects.filter(
        role__in=user_roles,
        model_name=model_name,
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

    # Gym Admin superusers keep full access. Developer accounts use Access Levels.
    if user.is_superuser:
        try:
            from gym_manager.brand import is_developer_account
            if not is_developer_account(user):
                return True
        except Exception:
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

    # Gym Admin superusers keep full access. Developer accounts report role permissions.
    if user.is_superuser:
        try:
            from gym_manager.brand import is_developer_account
            if not is_developer_account(user):
                return {
                    'is_superuser': True,
                    'permissions': {}
                }
        except Exception:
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
                'Member': {
                    'view': True, 'add': True, 'change': True, 'delete': True, 'export': True,
                    'audit': True, 'renew': True, 'edit_profile': True, 'bulk_email': True,
                    'change_reg_no': True,
                },
                'PaymentHistory': {
                    'view': True, 'add': True, 'change': True, 'delete': True, 'export': True,
                    'audit': True, 'refund': True, 'invoice': True,
                    'discount': True, 'split_payment': True, 'collect_dues': True,
                },
                'MemberMembership': {
                    'view': True, 'add': True, 'change': True, 'delete': True, 'export': True,
                    'audit': True, 'convert': True,
                    'upgrade': True, 'transfer': True, 'freeze': True, 'addon': True,
                },
                'MembershipPackage': {
                    'view': True, 'add': True, 'change': True, 'delete': True,
                },
                'MemberPlan': {
                    'view': True, 'add': True, 'change': True, 'delete': True, 'export': True,
                    'generate': True, 'email': True,
                },
                'Lead': {
                    'view': True, 'add': True, 'change': True, 'delete': True, 'export': True,
                    'manage': True,
                },
                'Employee': {
                    'view': True, 'add': True, 'change': True, 'delete': True,
                },
                'StaffShift': {
                    'view': True, 'add': True, 'change': True,
                },
                'Expense': {
                    'view': True, 'add': True, 'change': True, 'delete': True,
                },
                'Coupon': {
                    'view': True, 'add': True, 'change': True, 'delete': True,
                },
                'MemberReportCard': {
                    'view': True, 'add': True, 'change': True, 'delete': True,
                },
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
                'Member': {
                    'view': True, 'add': True, 'change': True, 'delete': False, 'export': True,
                    'audit': False, 'renew': True, 'edit_profile': True, 'bulk_email': True,
                    'change_reg_no': False,
                },
                'PaymentHistory': {
                    'view': True, 'add': True, 'change': True, 'delete': False, 'export': True,
                    'audit': False, 'refund': False, 'invoice': True,
                    'discount': True, 'split_payment': True, 'collect_dues': True,
                },
                'MemberMembership': {
                    'view': True, 'add': True, 'change': True, 'delete': False, 'export': True,
                    'audit': False, 'convert': False,
                    # Add-on days: Gym Owner / Admin only
                    'upgrade': True, 'transfer': True, 'freeze': True, 'addon': False,
                },
                'MembershipPackage': {
                    'view': True, 'add': False, 'change': False, 'delete': False,
                },
                'MemberPlan': {
                    'view': True, 'add': True, 'change': False, 'delete': False, 'export': True,
                    'generate': True, 'email': True,
                },
                'Lead': {
                    'view': True, 'add': True, 'change': True, 'delete': False, 'export': True,
                    'manage': False,
                },
                'Employee': {
                    'view': True, 'add': True, 'change': True, 'delete': False,
                },
                'StaffShift': {
                    'view': True, 'add': True, 'change': True,
                },
                'Expense': {
                    'view': True, 'add': True, 'change': True, 'delete': False,
                },
                'Coupon': {
                    'view': True, 'add': True, 'change': True, 'delete': False,
                },
                'MemberReportCard': {
                    'view': True, 'add': True, 'change': True, 'delete': False,
                },
                'ActivityLog': {'view': False},
                'AuditLog': {'view': False},
                'Role': {'manage': False},
                'UserRole': {'manage': False},
            }
        },
        {
            'name': 'Viewer',
            'description': 'Read-only access',
            'permissions': {
                'Member': {
                    'view': True, 'add': False, 'change': False, 'delete': False, 'export': False,
                    'audit': False, 'renew': False, 'edit_profile': False, 'bulk_email': False,
                },
                'PaymentHistory': {
                    'view': True, 'add': False, 'change': False, 'delete': False, 'export': False,
                    'audit': False, 'refund': False, 'invoice': False,
                    'discount': False, 'split_payment': False, 'collect_dues': False,
                },
                'MemberMembership': {
                    'view': True, 'add': False, 'change': False, 'delete': False, 'export': False,
                    'audit': False, 'convert': False,
                    'upgrade': False, 'transfer': False, 'freeze': False, 'addon': False,
                },
                'MembershipPackage': {
                    'view': True, 'add': False, 'change': False, 'delete': False,
                },
                'MemberPlan': {
                    'view': True, 'add': False, 'change': False, 'delete': False, 'export': False,
                    'generate': False, 'email': False,
                },
                'Lead': {
                    'view': True, 'add': False, 'change': False, 'delete': False, 'export': False,
                    'manage': False,
                },
                'Employee': {
                    'view': True, 'add': False, 'change': False, 'delete': False,
                },
                'StaffShift': {
                    'view': True, 'add': False, 'change': False,
                },
                'Expense': {
                    'view': True, 'add': False, 'change': False, 'delete': False,
                },
                'Coupon': {
                    'view': True, 'add': False, 'change': False, 'delete': False,
                },
                'MemberReportCard': {
                    'view': True, 'add': False, 'change': False, 'delete': False,
                },
            }
        }
    ]
    
    created_roles = []
    for role_data in roles_data:
        role, created = Role.objects.get_or_create(
            name=role_data['name'],
            defaults={
                'description': role_data['description'],
                'permissions': role_data['permissions']
            }
        )
        if created:
            created_roles.append(role.name)
    return created_roles


def ensure_permission_matrices():
    """Create PermissionMatrix rows for Admin / Staff / Viewer if missing."""
    admin_role = Role.objects.get(name='Admin')
    staff_role = Role.objects.get(name='Staff')
    viewer_role = Role.objects.get(name='Viewer')

    permission_data = [
        {
            'role': admin_role,
            'model_name': 'Member',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': True
        },
        {
            'role': admin_role,
            'model_name': 'PaymentHistory',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': True
        },
        {
            'role': admin_role,
            'model_name': 'MemberMembership',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': True
        },
        {
            'role': admin_role,
            'model_name': 'MembershipPackage',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': False, 'can_audit': False
        },
        {
            'role': admin_role,
            'model_name': 'MemberPlan',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': True
        },
        {
            'role': admin_role,
            'model_name': 'Lead',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': True
        },
        {
            'role': admin_role,
            'model_name': 'AttendanceRecord',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': False
        },
        {
            'role': admin_role,
            'model_name': 'Employee',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': False
        },
        {
            'role': admin_role,
            'model_name': 'StaffShift',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': True, 'can_audit': False
        },
        {
            'role': admin_role,
            'model_name': 'Expense',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': False, 'can_audit': False
        },
        {
            'role': admin_role,
            'model_name': 'Coupon',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': False, 'can_audit': False
        },
        {
            'role': admin_role,
            'model_name': 'MemberReportCard',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
            'can_export': False, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'Member',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': True, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'PaymentHistory',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': True, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'MemberMembership',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': True, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'MembershipPackage',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'MemberPlan',
            'can_view': True, 'can_add': True, 'can_change': False, 'can_delete': False,
            'can_export': True, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'Lead',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': True, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'AttendanceRecord',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': True, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'Employee',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'StaffShift',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'Expense',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'Coupon',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': staff_role,
            'model_name': 'MemberReportCard',
            'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'Member',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'PaymentHistory',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'MemberMembership',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'MembershipPackage',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'MemberPlan',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'Lead',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'Employee',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'StaffShift',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'Expense',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'Coupon',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'MemberReportCard',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
        {
            'role': viewer_role,
            'model_name': 'AttendanceRecord',
            'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
            'can_export': False, 'can_audit': False
        },
    ]

    created = 0
    for perm_data in permission_data:
        _, was_created = PermissionMatrix.objects.get_or_create(
            role=perm_data['role'],
            model_name=perm_data['model_name'],
            defaults=perm_data,
        )
        if was_created:
            created += 1
    return created


def ensure_member_report_card_role_permissions() -> int:
    """Patch existing Admin/Staff/Viewer roles with MemberReportCard permissions if missing."""
    desired = {
        'Admin': {'view': True, 'add': True, 'change': True, 'delete': True},
        'Staff': {'view': True, 'add': True, 'change': True, 'delete': False},
        'Viewer': {'view': True, 'add': False, 'change': False, 'delete': False},
    }
    updated = 0
    for role_name, card_perms in desired.items():
        role = Role.objects.filter(name=role_name).first()
        if not role:
            continue
        perms = dict(role.permissions or {})
        existing = perms.get('MemberReportCard') or {}
        if existing.get('view') is not None:
            continue
        perms['MemberReportCard'] = dict(card_perms)
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
        matrix, _ = PermissionMatrix.objects.get_or_create(role=role, model_name='MemberReportCard')
        matrix.can_view = bool(card_perms.get('view'))
        matrix.can_add = bool(card_perms.get('add'))
        matrix.can_change = bool(card_perms.get('change'))
        matrix.can_delete = bool(card_perms.get('delete'))
        matrix.save()
    return updated


def ensure_membership_package_role_permissions() -> int:
    """Add MembershipPackage permissions to existing roles when the key is missing."""
    desired = {
        'Admin': {'view': True, 'add': True, 'change': True, 'delete': True},
        'Staff': {'view': True, 'add': False, 'change': False, 'delete': False},
        'Viewer': {'view': True, 'add': False, 'change': False, 'delete': False},
    }
    for role_name, perms in _JOB_ROLE_PERMISSIONS.items():
        if 'MembershipPackage' not in (perms or {}):
            continue  # don't invent package keys on sparse GymOWl roles
        pkg = perms.get('MembershipPackage') or {
            'view': False, 'add': False, 'change': False, 'delete': False,
        }
        desired[role_name] = {
            'view': bool(pkg.get('view')),
            'add': bool(pkg.get('add')),
            'change': bool(pkg.get('change')),
            'delete': bool(pkg.get('delete')),
        }
    updated = 0
    for role_name, pkg_perms in desired.items():
        role = Role.objects.filter(name=role_name).first()
        if not role:
            continue
        perms = dict(role.permissions or {})
        existing = perms.get('MembershipPackage') or {}
        if existing.get('view') is not None:
            continue
        perms['MembershipPackage'] = dict(pkg_perms)
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
        matrix, _ = PermissionMatrix.objects.get_or_create(
            role=role, model_name='MembershipPackage'
        )
        matrix.can_view = bool(pkg_perms.get('view'))
        matrix.can_add = bool(pkg_perms.get('add'))
        matrix.can_change = bool(pkg_perms.get('change'))
        matrix.can_delete = bool(pkg_perms.get('delete'))
        matrix.save()
    return updated


def ensure_coupon_role_permissions() -> int:
    """Patch existing Admin/Staff/Viewer roles with Coupon permissions if missing."""
    desired = {
        'Admin': {'view': True, 'add': True, 'change': True, 'delete': True},
        'Staff': {'view': True, 'add': True, 'change': True, 'delete': False},
        'Viewer': {'view': True, 'add': False, 'change': False, 'delete': False},
    }
    updated = 0
    for role_name, coupon_perms in desired.items():
        role = Role.objects.filter(name=role_name).first()
        if not role:
            continue
        perms = dict(role.permissions or {})
        existing = perms.get('Coupon') or {}
        if existing.get('view') is not None:
            continue
        perms['Coupon'] = dict(coupon_perms)
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
        matrix, _ = PermissionMatrix.objects.get_or_create(role=role, model_name='Coupon')
        matrix.can_view = bool(coupon_perms.get('view'))
        matrix.can_add = bool(coupon_perms.get('add'))
        matrix.can_change = bool(coupon_perms.get('change'))
        matrix.can_delete = bool(coupon_perms.get('delete'))
        matrix.save()
    return updated


def ensure_member_plan_role_permissions() -> int:
    """Patch existing Admin/Staff/Viewer roles with MemberPlan permissions if missing."""
    desired = {
        'Admin': {
            'view': True, 'add': True, 'change': True, 'delete': True, 'export': True,
            'generate': True, 'email': True,
        },
        'Staff': {
            'view': True, 'add': True, 'change': False, 'delete': False, 'export': True,
            'generate': True, 'email': True,
        },
        'Viewer': {
            'view': True, 'add': False, 'change': False, 'delete': False, 'export': False,
            'generate': False, 'email': False,
        },
    }
    updated = 0
    for role_name, plan_perms in desired.items():
        role = Role.objects.filter(name=role_name).first()
        if not role:
            continue
        perms = dict(role.permissions or {})
        existing = perms.get('MemberPlan') or {}
        merged = dict(plan_perms)
        merged.update(existing)
        if existing == merged and 'MemberPlan' in perms:
            continue
        perms['MemberPlan'] = merged
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
    return updated


def ensure_member_change_reg_no_role_permissions() -> int:
    """Add Member.change_reg_no when missing; never overwrite owner Access Control."""
    desired = {
        'Admin': True,
        'Staff': False,
    }
    for role_name, perms in _JOB_ROLE_PERMISSIONS.items():
        member_preset = perms.get('Member') or {}
        if 'change_reg_no' not in member_preset:
            continue
        desired[role_name] = bool(member_preset.get('change_reg_no'))

    updated = 0
    for role_name, allow in desired.items():
        role = Role.objects.filter(name=role_name).first()
        if not role:
            continue
        perms = dict(role.permissions or {})
        member_perms = dict(perms.get('Member') or {})
        if 'change_reg_no' in member_perms:
            continue
        member_perms['change_reg_no'] = allow
        perms['Member'] = member_perms
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
    return updated


def ensure_member_bulk_email_role_permissions() -> int:
    """Patch Admin/Staff/Viewer Member.bulk_email if the key is missing."""
    desired = {
        'Admin': True,
        'Staff': True,
        'Viewer': False,
    }
    updated = 0
    for role_name, allow in desired.items():
        role = Role.objects.filter(name=role_name).first()
        if not role:
            continue
        perms = dict(role.permissions or {})
        member_perms = dict(perms.get('Member') or {})
        if 'bulk_email' in member_perms:
            continue
        member_perms['bulk_email'] = allow
        # If Staff/Admin already have export, keep bulk_email True even when desired is True
        if allow is False and member_perms.get('export'):
            # Viewer: export is False; leave as False
            pass
        perms['Member'] = member_perms
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
    return updated


def ensure_lead_role_permissions() -> int:
    """Patch existing Admin/Staff/Viewer roles with Lead (CRM) permissions if missing."""
    desired = {
        'Admin': {
            'view': True, 'add': True, 'change': True, 'delete': True, 'export': True, 'manage': True,
        },
        'Staff': {
            'view': True, 'add': True, 'change': True, 'delete': False, 'export': True, 'manage': False,
        },
        'Viewer': {
            'view': True, 'add': False, 'change': False, 'delete': False, 'export': False, 'manage': False,
        },
    }
    updated = 0
    for role_name, lead_perms in desired.items():
        role = Role.objects.filter(name=role_name).first()
        if not role:
            continue
        perms = dict(role.permissions or {})
        if 'Lead' in perms and isinstance(perms['Lead'], dict) and 'view' in perms['Lead']:
            continue
        perms['Lead'] = dict(lead_perms)
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
        # Keep matrix in sync for new Lead rows
        matrix, _ = PermissionMatrix.objects.get_or_create(role=role, model_name='Lead')
        matrix.can_view = bool(lead_perms.get('view'))
        matrix.can_add = bool(lead_perms.get('add'))
        matrix.can_change = bool(lead_perms.get('change')) or bool(lead_perms.get('manage'))
        matrix.can_delete = bool(lead_perms.get('delete'))
        matrix.can_export = bool(lead_perms.get('export'))
        matrix.save()
    return updated


# ---------------------------------------------------------------------------
# Job-role RBAC presets
# ---------------------------------------------------------------------------

# Mapping from Employee.job_role slug → Role name used in the RBAC system
JOB_ROLE_TO_RBAC_ROLE = {
    'gym_owner': 'Gym Owner',
    'branch_manager': 'Branch Manager',
    'front_desk': 'Front Desk',
    'sales_consultant': 'Sales Consultant',
    'receptionist': 'Receptionist',
    'diet_consultant': 'Diet Consultant',
    'personal_trainer': 'Personal Trainer',
    'general_trainer': 'General Trainer',
    'housekeeping': 'Housekeeping',
    'other': 'Staff',         # fallback to generic Staff role
}

# Full permission preset for each named job role
_F = True
_N = False

_JOB_ROLE_PERMISSIONS = {
    'Gym Owner': {
        'Member':          {'view': _F, 'add': _F, 'change': _F, 'delete': _F, 'export': _F, 'audit': _F, 'renew': _F, 'edit_profile': _F, 'bulk_email': _F, 'change_reg_no': _F},
        'PaymentHistory':  {'view': _F, 'add': _F, 'change': _F, 'delete': _F, 'export': _F, 'audit': _F, 'refund': _F, 'invoice': _F, 'discount': _F, 'split_payment': _F, 'collect_dues': _F},
        'MemberMembership':{'view': _F, 'add': _F, 'change': _F, 'delete': _F, 'export': _F, 'audit': _F, 'convert': _F, 'upgrade': _F, 'transfer': _F, 'freeze': _F, 'addon': _F},
        'MembershipPackage':{'view': _F, 'add': _F, 'change': _F, 'delete': _F},
        'MemberPlan':      {'view': _F, 'add': _F, 'change': _F, 'delete': _F, 'export': _F, 'generate': _F, 'email': _F},
        'Lead':            {'view': _F, 'add': _F, 'change': _F, 'delete': _F, 'export': _F, 'manage': _F},
        'Employee':        {'view': _F, 'add': _F, 'change': _F, 'delete': _F},
        'StaffShift':      {'view': _F, 'add': _F, 'change': _F},
        'Expense':         {'view': _F, 'add': _F, 'change': _F, 'delete': _F},
        'Coupon':          {'view': _F, 'add': _F, 'change': _F, 'delete': _F},
        'MemberReportCard':{'view': _F, 'add': _F, 'change': _F, 'delete': _F},
        'AttendanceRecord':{'view': _F, 'add': _F, 'change': _F, 'delete': _F, 'send_sms': _F},
        'AuditLog':        {'view': _F, 'export': _F},
        'ActivityLog':     {'view': _F, 'export': _F},
        'Role':            {'manage': _F},
        'UserRole':        {'manage': _F},
    },
    'Branch Manager': {
        'Member':          {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'audit': _N, 'renew': _F, 'edit_profile': _F, 'bulk_email': _F, 'change_reg_no': _N},
        'PaymentHistory':  {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'audit': _N, 'refund': _F, 'invoice': _F, 'discount': _F, 'split_payment': _F, 'collect_dues': _F},
        'MemberMembership':{'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'audit': _N, 'convert': _F, 'upgrade': _F, 'transfer': _F, 'freeze': _F, 'addon': _N},
        'MembershipPackage':{'view': _F, 'add': _F, 'change': _F, 'delete': _N},
        'MemberPlan':      {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'generate': _F, 'email': _F},
        'Lead':            {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'manage': _F},
        'Employee':        {'view': _F, 'add': _F, 'change': _F, 'delete': _N},
        'StaffShift':      {'view': _F, 'add': _F, 'change': _F},
        'Expense':         {'view': _F, 'add': _F, 'change': _F, 'delete': _N},
        'Coupon':          {'view': _F, 'add': _F, 'change': _F, 'delete': _N},
        'MemberReportCard':{'view': _F, 'add': _F, 'change': _F, 'delete': _N},
        'AttendanceRecord':{'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'send_sms': _F},
        'AuditLog':        {'view': _F},
        'ActivityLog':     {'view': _F},
    },
    'Front Desk': {
        'Member':          {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'audit': _N, 'renew': _F, 'edit_profile': _F, 'bulk_email': _N, 'change_reg_no': _N},
        'PaymentHistory':  {'view': _F, 'add': _F, 'change': _N, 'delete': _N, 'export': _F, 'audit': _N, 'refund': _N, 'invoice': _F, 'discount': _N, 'split_payment': _F, 'collect_dues': _F},
        'MemberMembership':{'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _N, 'audit': _N, 'convert': _N, 'upgrade': _F, 'transfer': _F, 'freeze': _F, 'addon': _N},
        'MembershipPackage':{'view': _F, 'add': _N, 'change': _N, 'delete': _N},
        'MemberPlan':      {'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'export': _N, 'generate': _N, 'email': _N},
        'Lead':            {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _N, 'manage': _N},
        'Employee':        {'view': _F, 'add': _N, 'change': _N, 'delete': _N},
        'AttendanceRecord':{'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'send_sms': _F},
        'StaffShift':      {'view': _F, 'add': _N, 'change': _N},
        'Coupon':          {'view': _F, 'add': _N, 'change': _N, 'delete': _N},  # view only — apply during renewals
        'MemberReportCard':{'view': _F, 'add': _N, 'change': _N, 'delete': _N},
    },
    # SHG Receptionist desk preset ∪ GymOWl Receptionist (`members`).
    # Keep SHG renew/payments/leads; GymOWl only added members view.
    'Receptionist': {
        'Member':          {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _N, 'audit': _N, 'renew': _F, 'edit_profile': _N, 'bulk_email': _N, 'change_reg_no': _N},
        'PaymentHistory':  {'view': _F, 'add': _F, 'change': _N, 'delete': _N, 'export': _N, 'audit': _N, 'refund': _N, 'invoice': _F, 'discount': _N, 'split_payment': _F, 'collect_dues': _F},
        'MemberMembership':{'view': _F, 'add': _F, 'change': _N, 'delete': _N, 'export': _N, 'audit': _N, 'convert': _N, 'upgrade': _N, 'transfer': _N, 'freeze': _N, 'addon': _N},
        'MembershipPackage':{'view': _N, 'add': _N, 'change': _N, 'delete': _N},
        'MemberPlan':      {'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'export': _N, 'generate': _N, 'email': _N},
        'Lead':            {'view': _F, 'add': _F, 'change': _N, 'delete': _N, 'export': _N, 'manage': _N, 'sale': _N, 'schedule_followup': _N, 'followup_done': _N, 'followup_response': _N, 'bulk_assign': _N, 'send_sms': _N},
        'AttendanceRecord':{'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'send_sms': _F},
        'Coupon':          {'view': _F, 'add': _N, 'change': _N, 'delete': _N},  # view only — apply during renewals
        'Employee':        {'view': _N, 'add': _N, 'change': _N, 'delete': _N},
        'Expense':         {'view': _N, 'add': _N, 'change': _N, 'delete': _N},
    },
    # SHG desk sales ∪ GymOWl Sales consultant (42 checks): renew/resale/upgrade,
    # pay balance, enquiry/follow-up verbs, packages, diet assign, workout card,
    # reports/export. No addon/freeze/transfer/employees/expenses.
    'Sales Consultant': {
        'Member':          {'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'audit': _N, 'renew': _F, 'edit_profile': _N, 'bulk_email': _N, 'change_reg_no': _N},
        'PaymentHistory':  {'view': _F, 'add': _F, 'change': _N, 'delete': _N, 'export': _F, 'audit': _N, 'refund': _N, 'invoice': _F, 'discount': _N, 'split_payment': _F, 'collect_dues': _F},
        'MemberMembership':{'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'audit': _N, 'convert': _N, 'upgrade': _F, 'transfer': _N, 'freeze': _N, 'addon': _N},
        'MembershipPackage':{'view': _F, 'add': _N, 'change': _N, 'delete': _N},
        'MemberPlan':      {'view': _F, 'add': _N, 'change': _F, 'delete': _N, 'export': _N, 'generate': _N, 'email': _N},
        'Lead':            {
            'view': _F, 'add': _F, 'change': _F, 'delete': _N, 'export': _F, 'manage': _F,
            'sale': _F, 'schedule_followup': _F, 'followup_done': _F, 'followup_response': _F,
            'bulk_assign': _F, 'send_sms': _N,
        },
        'AttendanceRecord':{'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'send_sms': _F},
        'MemberReportCard':{'view': _F, 'add': _N, 'change': _N, 'delete': _N},
        'Coupon':          {'view': _F, 'add': _N, 'change': _N, 'delete': _N},
        'Employee':        {'view': _N, 'add': _N, 'change': _N, 'delete': _N},
        'Expense':         {'view': _N, 'add': _N, 'change': _N, 'delete': _N},
    },
    'Diet Consultant': {
        'Member':          {'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'export': _N, 'audit': _N, 'renew': _N, 'edit_profile': _N, 'bulk_email': _N, 'change_reg_no': _N},
        'MemberReportCard':{'view': _F, 'add': _F, 'change': _F, 'delete': _N},
        'AttendanceRecord':{'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'send_sms': _N},
    },
    # SHG Personal Trainer ∪ GymOWl Personal trainer (`attendance report`).
    # Keep SHG member view + report card + shifts; GymOWl only added attendance.
    'Personal Trainer': {
        'Member':          {'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'export': _N, 'audit': _N, 'renew': _N, 'edit_profile': _N, 'bulk_email': _N, 'change_reg_no': _N},
        'MemberReportCard':{'view': _F, 'add': _F, 'change': _F, 'delete': _N},
        'AttendanceRecord':{'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'send_sms': _N},
        'StaffShift':      {'view': _F, 'add': _N, 'change': _N},
        'Employee':        {'view': _N, 'add': _N, 'change': _N, 'delete': _N},
        'Expense':         {'view': _N, 'add': _N, 'change': _N, 'delete': _N},
    },
    'General Trainer': {
        'Member':          {'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'export': _N, 'audit': _N, 'renew': _N, 'edit_profile': _N, 'bulk_email': _N, 'change_reg_no': _N},
        'AttendanceRecord':{'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'send_sms': _N},
        'StaffShift':      {'view': _F, 'add': _N, 'change': _N},
    },
    'Housekeeping': {
        'AttendanceRecord':{'view': _F, 'add': _N, 'change': _N, 'delete': _N, 'send_sms': _N},
    },
}


def ensure_payment_sale_permissions() -> int:
    """
    Store Add / Discount / Split / Collect dues on each role when the preset grants
    them and the saved JSON does not have the key yet. Existing True/False stay.
    """
    desired = {
        'Admin': {
            'add': True, 'discount': True, 'split_payment': True, 'collect_dues': True,
        },
        'Staff': {
            'add': True, 'discount': True, 'split_payment': True, 'collect_dues': True,
        },
        'Viewer': {
            'add': False, 'discount': False, 'split_payment': False, 'collect_dues': False,
        },
    }
    for role_name, perms in _JOB_ROLE_PERMISSIONS.items():
        if 'PaymentHistory' not in (perms or {}):
            continue  # don't invent payment keys on sparse GymOWl roles
        pay = perms.get('PaymentHistory') or {}
        desired[role_name] = {
            'add': bool(pay.get('add')),
            'discount': bool(pay.get('discount')),
            'split_payment': bool(pay.get('split_payment')),
            'collect_dues': bool(pay.get('collect_dues')),
        }
    updated = 0
    for role in Role.objects.all():
        grant = desired.get(role.name)
        if not grant:
            continue
        perms = dict(role.permissions or {})
        pay = dict(perms.get('PaymentHistory') or {})
        changed = False
        for key, value in grant.items():
            if key not in pay and value:
                pay[key] = True
                changed = True
        if not changed:
            continue
        perms['PaymentHistory'] = pay
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
    return updated


def ensure_membership_ops_permissions() -> int:
    """
    Backfill upgrade / transfer / freeze / addon on MemberMembership when missing.
    Existing explicit True/False (owner Access Control) are never overwritten.
    """
    desired = {
        'Admin': {'upgrade': True, 'transfer': True, 'freeze': True, 'addon': True},
        'Staff': {'upgrade': True, 'transfer': True, 'freeze': True, 'addon': False},
        'Viewer': {'upgrade': False, 'transfer': False, 'freeze': False, 'addon': False},
    }
    for role_name, perms in _JOB_ROLE_PERMISSIONS.items():
        if 'MemberMembership' not in (perms or {}):
            continue  # don't invent membership-ops keys on sparse GymOWl roles
        mm = perms.get('MemberMembership') or {}
        desired[role_name] = {
            'upgrade': bool(mm.get('upgrade')),
            'transfer': bool(mm.get('transfer')),
            'freeze': bool(mm.get('freeze')),
            'addon': bool(mm.get('addon')),
        }
    updated = 0
    for role in Role.objects.all():
        grant = desired.get(role.name)
        if not grant:
            continue
        perms = dict(role.permissions or {})
        mm = dict(perms.get('MemberMembership') or {})
        changed = False
        for key, value in grant.items():
            if key in mm:
                continue
            mm[key] = value
            changed = True
        if not changed:
            continue
        perms['MemberMembership'] = mm
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
    return updated


def ensure_attendance_followup_sms_permissions() -> int:
    """Fill AttendanceRecord.send_sms only when the key is missing.

    Explicit True/False from Access Control is never overwritten.
    """
    desk_on = {
        'Gym Owner',
        'Admin',
        'Branch Manager',
        'Front Desk',
        'Receptionist',
        'Sales Consultant',
    }
    updated = 0
    for role in Role.objects.all():
        perms = dict(role.permissions or {})
        att = dict(perms.get('AttendanceRecord') or {})
        if not att or 'send_sms' in att:
            continue
        att['send_sms'] = role.name in desk_on
        perms['AttendanceRecord'] = att
        role.permissions = perms
        role.save(update_fields=['permissions'])
        updated += 1
    return updated


# Historical GymOWl desk roles — use only with an *explicit* force_sync call
# (disaster recovery / test setup). Never auto-overwrite on migrate.
_GYMOWL_SYNCED_JOB_ROLES = ('Receptionist', 'Sales Consultant', 'Personal Trainer')


def force_sync_job_role_permissions(role_names=None) -> list:
    """
    Overwrite Role.permissions from _JOB_ROLE_PERMISSIONS for the given names.

    Default: **no roles** — owner Access Control ticks for every staff role
    (incl. Receptionist / Sales Consultant / Personal Trainer / Branch Manager)
    must survive migrate / ensure_default_roles.

    Pass ``_GYMOWL_SYNCED_JOB_ROLES`` or ``tuple(_JOB_ROLE_PERMISSIONS.keys())``
    only for explicit restore / test setup.
    Returns names that changed.
    """
    names = tuple(role_names) if role_names is not None else ()
    updated = []
    for role_name in names:
        permissions = _JOB_ROLE_PERMISSIONS.get(role_name)
        if permissions is None:
            continue
        role, _ = Role.objects.get_or_create(
            name=role_name,
            defaults={
                'description': f'Default permissions for {role_name}',
                'permissions': permissions,
            },
        )
        if role.permissions != permissions:
            role.permissions = permissions
            role.description = role.description or f'Default permissions for {role_name}'
            role.save(update_fields=['permissions', 'description'])
            updated.append(role_name)
    return updated


def seed_job_role_roles() -> list:
    """
    Idempotently create one Role row per named job role (incl. Sales Consultant).
    Returns list of newly-created role names.
    Safe to call repeatedly — skips already-existing rows.
    Does not overwrite permissions on existing roles (owner Access Control wins).
    """
    created = []
    for role_name, permissions in _JOB_ROLE_PERMISSIONS.items():
        role, was_created = Role.objects.get_or_create(
            name=role_name,
            defaults={
                'description': f'Default permissions for {role_name}',
                'permissions': permissions,
            }
        )
        if was_created:
            created.append(role_name)
    return created


def assign_role_for_employee(employee) -> None:
    """
    Assign RBAC Role(s) for an employee's job role(s).

    Supports multiple job roles: unions permissions via multiple UserRole rows.
    Stale job-role assignments (from the known job-role map) are removed.
    If the employee has no linked User, does nothing.
    """
    if not employee.user:
        return

    slugs = []
    try:
        slugs = employee.get_job_role_slugs()
    except Exception:
        if getattr(employee, 'job_role', None):
            slugs = [employee.job_role]
    if not slugs:
        slugs = ['other']

    desired_names = {
        JOB_ROLE_TO_RBAC_ROLE.get(slug, 'Staff') for slug in slugs
    }
    known_job_role_names = set(JOB_ROLE_TO_RBAC_ROLE.values()) | {'Staff'}

    try:
        from members.models import UserRole
        stale = UserRole.objects.filter(
            user=employee.user,
            role__name__in=known_job_role_names,
        ).exclude(role__name__in=desired_names)
        stale.delete()
    except Exception:
        pass

    for role_name in desired_names:
        try:
            assign_role_to_user(employee.user, role_name)
        except Exception:
            pass


def ensure_default_roles(*, assign_users: bool = True) -> dict:
    """
    Idempotent bootstrap: default Access Levels + matrices + basic assignments.
    Safe after DB reset / migrate / setup_users.
    """
    from django.contrib.auth.models import User

    from members.models import UserProfile

    result = {'roles_created': [], 'matrices_created': 0, 'assignments': 0}

    result['roles_created'] = create_default_roles()

    try:
        result['matrices_created'] = ensure_permission_matrices()
    except Role.DoesNotExist:
        result['roles_created'] = create_default_roles()
        result['matrices_created'] = ensure_permission_matrices()

    # Seed named job-role Roles (idempotent)
    job_created = seed_job_role_roles()
    result['roles_created'] = list(result['roles_created']) + job_created

    ensure_member_plan_role_permissions()
    ensure_member_report_card_role_permissions()
    ensure_coupon_role_permissions()
    ensure_membership_package_role_permissions()
    ensure_member_bulk_email_role_permissions()
    ensure_member_change_reg_no_role_permissions()
    ensure_lead_role_permissions()
    ensure_payment_sale_permissions()
    ensure_membership_ops_permissions()
    ensure_attendance_followup_sms_permissions()
    # Do not force-sync job-role JSON here — owner Access Control edits for all
    # staff roles must persist across migrate / ensure_default_roles.

    if not assign_users:
        return result

    from gym_manager.brand import is_developer_account
    from members.models import Employee

    # Assign Access Levels to all active users (including developers — no permission bypass)
    for user in User.objects.filter(is_active=True):
        try:
            profile = getattr(user, 'profile', None)
            if profile is None:
                profile = UserProfile.objects.filter(user=user).first()

            if is_developer_account(user):
                # Superuser developers → Admin level; Staff-login developers → Staff level
                role_name = 'Admin' if user.is_superuser else 'Staff'
                _, created = assign_role_to_user(user, role_name)
                if created:
                    result['assignments'] += 1
                continue

            if user.is_superuser or (profile and profile.account_type == UserProfile.ACCOUNT_ADMIN):
                _, created = assign_role_to_user(user, 'Admin')
                if created:
                    result['assignments'] += 1
                continue

            # Linked employees with job roles use job-role RBAC only — never also
            # pile on generic Staff (OR-union would leak freeze/discount/etc.).
            emp = Employee.objects.filter(user=user).first()
            if emp is not None:
                slugs = []
                try:
                    slugs = emp.get_job_role_slugs()
                except Exception:
                    if getattr(emp, 'job_role', None):
                        slugs = [emp.job_role]
                if slugs and slugs != ['other']:
                    before = UserRole.objects.filter(user=user, is_active=True).count()
                    assign_role_for_employee(emp)
                    after = UserRole.objects.filter(user=user, is_active=True).count()
                    if after > before:
                        result['assignments'] += after - before
                    continue

            if profile and profile.account_type == UserProfile.ACCOUNT_STAFF:
                _, created = assign_role_to_user(user, 'Staff')
                if created:
                    result['assignments'] += 1
            elif user.is_staff and not user.is_superuser:
                _, created = assign_role_to_user(user, 'Staff')
                if created:
                    result['assignments'] += 1
        except Exception:
            continue

    return result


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
