"""Helpers for CRM assignee dropdowns."""

from django.contrib.auth.models import User

from gym_manager.brand import is_developer_account


def assignable_users_queryset():
    """Active users for lead assignment, excluding developer + pending setup accounts."""
    excluded_ids = []
    for user in User.objects.filter(is_active=True).only('id', 'username', 'email'):
        if is_developer_account(user):
            excluded_ids.append(user.id)
        elif (user.username or '').startswith('__pending_'):
            excluded_ids.append(user.id)

    qs = User.objects.filter(is_active=True).order_by('username')
    if excluded_ids:
        qs = qs.exclude(id__in=excluded_ids)
    return qs
