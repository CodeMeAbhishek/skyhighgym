"""CRM permission helpers — reuse Access Levels (Lead model)."""
from django.core.exceptions import PermissionDenied

from members.enhanced_permissions import has_model_permission


def require_lead_permission(user, action='view'):
    if not has_model_permission(user, 'Lead', action):
        raise PermissionDenied(f'You do not have permission to {action} CRM leads.')


class LeadPermissionMixin:
    """Class-based view mixin. Set lead_permission = 'view'|'add'|'change'|'delete'."""
    lead_permission = 'view'

    def dispatch(self, request, *args, **kwargs):
        require_lead_permission(request.user, self.lead_permission)
        return super().dispatch(request, *args, **kwargs)
