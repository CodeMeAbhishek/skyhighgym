"""Reissue member registration numbers (target series → next allocate only)."""

from __future__ import annotations

from typing import Optional

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from members.enhanced_permissions import has_model_permission
from members.models import Member, MemberRegNoChangeLog
from members.utils.reg_no_series import (
    allocate_reg_no,
    normalize_reg_series,
    series_key_from_reg_no,
)


def can_change_member_reg_no(user) -> bool:
    return bool(user and user.is_authenticated and has_model_permission(user, 'Member', 'change_reg_no'))


@transaction.atomic
def reissue_member_reg_no(
    member: Member,
    *,
    target_series: str,
    actor,
    source: str,
    payment=None,
    reason: str = '',
    request=None,
) -> str:
    """
    Allocate the next Reg No in target_series and assign to member.
    Caller must hold change_reg_no permission (checked here).
    """
    if not can_change_member_reg_no(actor):
        raise PermissionDenied('You do not have permission to change registration numbers.')

    if source not in dict(MemberRegNoChangeLog.SOURCE_CHOICES):
        raise ValidationError('Invalid registration reissue source.')

    series = normalize_reg_series(target_series)
    old_reg = (member.reg_no or '').strip()
    if not old_reg:
        raise ValidationError('Member has no registration number to reissue.')

    new_reg = allocate_reg_no(series)
    if new_reg.upper() == old_reg.upper():
        raise ValidationError(
            'The next number in that series matches the current registration number. '
            'Choose another series or try again later.'
        )

    updated = Member.all_objects.filter(pk=member.pk).update(reg_no=new_reg)
    if not updated:
        raise ValidationError('Member record could not be updated.')

    member.reg_no = new_reg

    MemberRegNoChangeLog.objects.create(
        member=member,
        old_reg_no=old_reg,
        new_reg_no=new_reg,
        target_series=series,
        source=source,
        payment=payment,
        changed_by=actor if getattr(actor, 'is_authenticated', False) else None,
        reason=(reason or '').strip()[:255],
    )

    from members.audit_utils import log_activity, log_audit

    before_series = series_key_from_reg_no(old_reg)
    log_audit(
        model_name='Member',
        object_id=member.pk,
        action='UPDATE',
        before_data={'reg_no': old_reg, 'series': before_series},
        after_data={'reg_no': new_reg, 'series': series, 'source': source},
        user=actor,
        request=request,
        reason=reason or f'Reissued registration ({source})',
    )
    log_activity(
        user=actor,
        action='Registration number reissued',
        description=(
            f'{member.name}: {old_reg} → {new_reg} '
            f'(series {series}, via {source})'
        ),
        request=request,
        additional_data={
            'member_id': member.pk,
            'old_reg_no': old_reg,
            'new_reg_no': new_reg,
            'target_series': series,
            'source': source,
            'payment_id': getattr(payment, 'pk', None),
        },
    )
    return new_reg


def maybe_reissue_from_sale_form(
    member: Member,
    *,
    cleaned_data: dict,
    actor,
    source: str,
    payment=None,
    request=None,
) -> Optional[str]:
    """Run reissue when sale form has reissue_reg_no + reg_no_series."""
    if not cleaned_data.get('reissue_reg_no'):
        return None
    series = cleaned_data.get('reg_no_series') or 'A'
    return reissue_member_reg_no(
        member,
        target_series=series,
        actor=actor,
        source=source,
        payment=payment,
        reason=(cleaned_data.get('reissue_reg_reason') or '').strip(),
        request=request,
    )