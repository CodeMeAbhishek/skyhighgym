from django import template
from django.apps import apps
from members.permissions import has_permission as check_has_permission

register = template.Library()

@register.simple_tag
def has_perm(user, perm_string):
    """
    Template tag to check permissions using the custom has_permission function.
    Usage: {% has_perm request.user 'members.change_member' as can_change_member %}
    """
    if not user.is_authenticated:
        return False

    try:
        app_label, perm_name = perm_string.split('.')
        action, model_name = perm_name.split('_', 1)
        model = apps.get_model(app_label, model_name)
        return check_has_permission(user, model, action)
    except (ValueError, LookupError):
        return False
