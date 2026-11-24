"""Finalize lead → member conversion bookkeeping."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from django.utils import timezone

from crm.models import Lead, LeadConversion, LeadStatus


def mark_lead_converted(
    *,
    lead: Lead,
    member,
    user,
    conversion_value: Optional[Decimal] = None,
    notes: str = '',
) -> Lead:
    """Link member, stamp conversion, set Converted status, complete open follow-ups."""
    converted_status = (
        LeadStatus.objects.filter(name__iexact='Converted').first()
        or LeadStatus.objects.filter(is_final=True).exclude(name__iexact='Lost').first()
    )

    LeadConversion.objects.create(
        lead=lead,
        converted_to_member=member,
        conversion_value=conversion_value if conversion_value is not None else Decimal('0'),
        conversion_date=timezone.now().date(),
        notes=notes or f'Converted to member {member.name} (Reg: {member.reg_no})',
        created_by=user,
    )

    lead.converted_to_member = member
    lead.converted_at = timezone.now()
    lead.score_tier = Lead.SCORE_HOT
    update_fields = ['converted_to_member', 'converted_at', 'score_tier', 'updated_at']
    if converted_status and lead.status_id != converted_status.pk:
        lead.status = converted_status
        update_fields.append('status')
    lead.save(update_fields=update_fields, skip_score_refresh=True)

    lead.follow_ups.filter(completed=False).update(
        completed=True,
        completed_at=timezone.now(),
        completed_by=user,
    )
    return lead
