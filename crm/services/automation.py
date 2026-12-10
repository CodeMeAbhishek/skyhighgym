"""Lead assignment and automatic follow-up scheduling."""

from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from crm.models import CRMSettings, Lead, LeadFollowUp
from crm.user_choices import assignable_users_queryset


def pick_auto_assignee():
    """Least-loaded active CRM user (open non-final leads)."""
    users = list(assignable_users_queryset())
    if not users:
        return None
    open_filter = Q(status__is_final=False) | Q(converted_to_member__isnull=True)
    ranked = (
        Lead.all_objects.filter(assigned_to__in=users)
        .filter(open_filter)
        .exclude(status__name__iexact='Converted')
        .exclude(status__name__iexact='Lost')
        .values('assigned_to')
        .annotate(open_count=Count('id'))
    )
    counts = {row['assigned_to']: row['open_count'] for row in ranked}
    return min(users, key=lambda u: counts.get(u.pk, 0))


def maybe_auto_assign(lead: Lead) -> Lead:
    settings = CRMSettings.get_settings()
    if not settings.auto_assign_leads:
        return lead
    if lead.assigned_to_id:
        return lead
    assignee = pick_auto_assignee()
    if assignee:
        lead.assigned_to = assignee
        lead.save(update_fields=['assigned_to', 'updated_at'])
    return lead


def ensure_default_follow_up(lead: Lead, *, created_by=None) -> LeadFollowUp | None:
    """Create the first follow-up if none exist for this lead."""
    if lead.converted_to_member_id:
        return None
    if lead.follow_ups.filter(completed=False).exists():
        return None
    settings = CRMSettings.get_settings()
    days = max(1, int(settings.default_follow_up_days or 3))
    actor = created_by or lead.assigned_to
    if actor is None:
        # Need a user FK — fall back to first assignable, else skip
        users = list(assignable_users_queryset()[:1])
        if not users:
            return None
        actor = users[0]
    return LeadFollowUp.objects.create(
        lead=lead,
        scheduled_date=timezone.now() + timedelta(days=days),
        notes='Auto-scheduled follow-up',
        created_by=actor,
    )
