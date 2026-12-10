"""
Referral reward: +1 month on referrer's active GP/PP when a new member joins
with a membership of at least 12 months.
"""
from dateutil.relativedelta import relativedelta
from django.db import transaction
from django.utils import timezone

from .audit_utils import log_activity, log_audit
from .models import MemberMembership, MemberReferralReward

MIN_REFERRED_MEMBERSHIP_MONTHS = 12


def get_active_memberships_for_referral(member):
    """
    Currently active GP and/or PP memberships for referral extension.
    Active = today in [start_date, end_date], not transferred, not suspended.
    """
    today = timezone.now().date()
    return list(
        MemberMembership.all_objects.filter(
            member=member,
            program_type__in=['GP', 'PP'],
            start_date__lte=today,
            end_date__gte=today,
            transferred_to__isnull=True,
            is_suspended=False,
        ).order_by('program_type', 'end_date')
    )


def membership_spans_at_least_months(membership, months=MIN_REFERRED_MEMBERSHIP_MONTHS) -> bool:
    """True when end_date is at least `months` after start_date."""
    if not membership or not membership.start_date or not membership.end_date:
        return False
    return membership.end_date >= membership.start_date + relativedelta(months=months)


def referred_member_qualifies_for_bonus(referred_member) -> tuple[bool, str]:
    """
    Referral bonus applies only if the new member has at least one GP/PP
    membership lasting >= 12 months (1 year).

    Returns (qualifies, detail_note).
    """
    memberships = list(
        MemberMembership.all_objects.filter(
            member=referred_member,
            program_type__in=['GP', 'PP'],
            transferred_to__isnull=True,
        ).order_by('start_date', 'pk')
    )
    if not memberships:
        return False, 'Referred member has no membership period yet.'

    for m in memberships:
        if membership_spans_at_least_months(m):
            return True, (
                f'Qualified via {m.program_type} {m.plan} '
                f'({m.start_date} → {m.end_date}).'
            )

    details = []
    for m in memberships:
        details.append(
            f'{m.program_type} {m.plan}: {m.start_date} → {m.end_date}'
        )
    return False, (
        f'Referred membership must be at least {MIN_REFERRED_MEMBERSHIP_MONTHS} months '
        f'(1 year). Found: {"; ".join(details)}.'
    )


@transaction.atomic
def apply_referral_reward(*, referred_member, referrer, user=None, request=None):
    """
    Extend each of the referrer's active GP/PP memberships by 1 month,
    only when the referred member's membership is >= 12 months.

    Idempotent via OneToOne MemberReferralReward on referred_member.
    Returns the reward instance (existing or newly created).
    """
    if not referred_member or not referrer:
        return None
    if referred_member.pk == referrer.pk:
        return None

    existing = MemberReferralReward.objects.filter(referred_member=referred_member).first()
    if existing:
        return existing

    qualifies, qualify_note = referred_member_qualifies_for_bonus(referred_member)
    if not qualifies:
        reward = MemberReferralReward.objects.create(
            referred_member=referred_member,
            referrer=referrer,
            status=MemberReferralReward.STATUS_SKIPPED_SHORT,
            extensions=[],
            notes=qualify_note,
            applied_by=user if (user and getattr(user, 'is_authenticated', False)) else None,
        )
        log_audit(
            model_name='MemberReferralReward',
            object_id=reward.pk,
            action='CREATE',
            after_data={
                'status': reward.status,
                'referred_member_id': referred_member.pk,
                'referred_reg_no': referred_member.reg_no,
                'referrer_id': referrer.pk,
                'referrer_reg_no': referrer.reg_no,
                'notes': qualify_note,
            },
            user=user,
            request=request,
            reason='Referral reward skipped — referred membership under 12 months',
        )
        if user and getattr(user, 'is_authenticated', False):
            log_activity(
                user=user,
                action='Referral Reward Skipped',
                description=(
                    f'{referred_member.name} ({referred_member.reg_no}) referred by '
                    f'{referrer.name} ({referrer.reg_no}) — membership under 12 months'
                ),
                request=request,
            )
        return reward

    active = get_active_memberships_for_referral(referrer)
    extensions = []

    if not active:
        reward = MemberReferralReward.objects.create(
            referred_member=referred_member,
            referrer=referrer,
            status=MemberReferralReward.STATUS_SKIPPED,
            extensions=[],
            notes='No active GP/PP membership on referrer at join time. ' + qualify_note,
            applied_by=user if (user and getattr(user, 'is_authenticated', False)) else None,
        )
        log_audit(
            model_name='MemberReferralReward',
            object_id=reward.pk,
            action='CREATE',
            after_data={
                'status': reward.status,
                'referred_member_id': referred_member.pk,
                'referred_reg_no': referred_member.reg_no,
                'referrer_id': referrer.pk,
                'referrer_reg_no': referrer.reg_no,
            },
            user=user,
            request=request,
            reason='Referral reward skipped — referrer has no active membership',
        )
        if user and getattr(user, 'is_authenticated', False):
            log_activity(
                user=user,
                action='Referral Reward Skipped',
                description=(
                    f'{referred_member.name} ({referred_member.reg_no}) referred by '
                    f'{referrer.name} ({referrer.reg_no}) — no active membership to extend'
                ),
                request=request,
            )
        return reward

    for membership in active:
        old_end = membership.end_date
        new_end = old_end + relativedelta(months=1)
        note_line = (
            f'Referral bonus +1 month for {referred_member.reg_no} '
            f'({referred_member.name}, >=12 month membership): {old_end} → {new_end}'
        )
        existing_notes = (membership.notes or '').strip()
        membership.end_date = new_end
        membership.notes = f'{existing_notes}\n{note_line}'.strip() if existing_notes else note_line
        membership.save(update_fields=['end_date', 'notes'])
        try:
            from members.utils.scheduled_blocks import schedule_block_for_membership
            schedule_block_for_membership(membership)
        except Exception:
            pass
        extensions.append({
            'membership_id': membership.pk,
            'program_type': membership.program_type,
            'old_end': old_end.isoformat() if old_end else None,
            'new_end': new_end.isoformat() if new_end else None,
        })
        log_audit(
            model_name='MemberMembership',
            object_id=membership.pk,
            action='UPDATE',
            before_data={'end_date': old_end.isoformat() if old_end else None},
            after_data={
                'end_date': new_end.isoformat() if new_end else None,
                'reason': 'referral_bonus',
                'referred_member_id': referred_member.pk,
                'referred_reg_no': referred_member.reg_no,
                'min_referred_months': MIN_REFERRED_MEMBERSHIP_MONTHS,
            },
            user=user,
            request=request,
            reason=f'Referral +1 month for referring {referred_member.reg_no} (12+ month plan)',
        )

    reward = MemberReferralReward.objects.create(
        referred_member=referred_member,
        referrer=referrer,
        status=MemberReferralReward.STATUS_APPLIED,
        extensions=extensions,
        notes=f'Extended {len(extensions)} membership(s) by 1 month. {qualify_note}',
        applied_by=user if (user and getattr(user, 'is_authenticated', False)) else None,
    )
    log_audit(
        model_name='MemberReferralReward',
        object_id=reward.pk,
        action='CREATE',
        after_data={
            'status': reward.status,
            'referred_member_id': referred_member.pk,
            'referred_reg_no': referred_member.reg_no,
            'referrer_id': referrer.pk,
            'referrer_reg_no': referrer.reg_no,
            'extensions': extensions,
        },
        user=user,
        request=request,
        reason='Referral reward applied (+1 month for 12+ month referral)',
    )
    programs = ', '.join(e['program_type'] for e in extensions)
    if user and getattr(user, 'is_authenticated', False):
        log_activity(
            user=user,
            action='Referral Reward Applied',
            description=(
                f'{referred_member.name} ({referred_member.reg_no}) referred by '
                f'{referrer.name} ({referrer.reg_no}) — extended {programs} by 1 month '
                f'(referred membership >= 12 months)'
            ),
            request=request,
            additional_data={'extensions': extensions},
        )
    return reward
