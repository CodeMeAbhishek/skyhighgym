from django.contrib.auth.models import User
from django.contrib import admin

def _get_admin_class_for_model(model):
    """Helper to get the ModelAdmin class for a given model."""
    try:
        return admin.site._registry[model]
    except KeyError:
        return None

def has_permission(user: User, model, action: str) -> bool:
    """
    Checks if a user has a specific permission (add, change, delete) for a model,
    based on the logic in the model's registered ModelAdmin class.

    Args:
        user: The user instance.
        model: The model class.
        action: The permission to check ('add', 'change', 'delete').

    Returns:
        True if the user has permission, False otherwise.
    """
    if not user.is_authenticated:
        return False

    if user.is_superuser:
        return True

    admin_class = _get_admin_class_for_model(model)
    if not admin_class:
        # If no admin class is registered, fall back to default Django permissions
        return user.has_perm(f'{model._meta.app_label}.{action}_{model._meta.model_name}')

    perm_method_name = f'has_{action}_permission'
    if hasattr(admin_class, perm_method_name):
        # Create a mock request for permission checking
        from django.test import RequestFactory
        factory = RequestFactory()
        request = factory.get('/')
        request.user = user
        
        # The permission methods are bound methods of the admin_class instance
        # and are called as admin_instance.has_xxx_permission(request)
        return getattr(admin_class, perm_method_name)(request)

    # Fallback for safety, though StaffRestrictedAdmin should always have the methods.
    return False
