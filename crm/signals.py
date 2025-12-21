from django.db.models.signals import pre_delete
from django.dispatch import receiver

from members.models import Member
from .models import Lead


@receiver(pre_delete, sender=Member)
def delete_lead_when_member_deleted(sender, instance: Member, **kwargs):
    """When a converted member is deleted anywhere, also remove its originating lead(s).

    Rationale: after conversion, the CRM lead should not linger and point to a
    non-existent member. Deleting the lead prevents the UI from showing a
    permanently "converted" lead whose member has been removed.
    """
    try:
        Lead.objects.filter(converted_to_member_id=instance.pk).delete()
    except Exception:
        # Fail-safe: never block delete operations
        pass


