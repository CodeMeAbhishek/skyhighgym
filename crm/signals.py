from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver

from members.models import Member
from .models import Lead


@receiver(post_save, sender=Lead)
def lead_created_automation(sender, instance: Lead, created: bool, **kwargs):
    """Auto-assign and schedule the first follow-up for new leads."""
    if not created:
        return
    try:
        from crm.services.automation import ensure_default_follow_up, maybe_auto_assign

        lead = maybe_auto_assign(instance)
        ensure_default_follow_up(lead, created_by=lead.assigned_to)
    except Exception:
        # Never block lead creation on automation failure
        pass


@receiver(pre_delete, sender=Member)
def delete_lead_when_member_deleted(sender, instance: Member, **kwargs):
    """When a converted member is deleted anywhere, also remove its originating lead(s).

    Rationale: after conversion, the CRM lead should not linger and point to a
    non-existent member. Deleting the lead prevents the UI from showing a
    permanently "converted" lead whose member has been removed.
    """
    try:
        Lead.all_objects.filter(converted_to_member_id=instance.pk).delete()
    except Exception:
        # Fail-safe: never block delete operations
        pass


