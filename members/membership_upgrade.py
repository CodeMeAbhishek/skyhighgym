"""Membership upgrade helpers — credit remaining paid value toward a new package."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

from .models import MemberMembership, MembershipPackage, PaymentHistory

ZERO = Decimal('0.00')


def _q(amount) -> Decimal:
    if amount is None:
        return ZERO
    return Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def period_paid_total(membership: MemberMembership) -> Decimal:
    """Net positive payments on this period (excludes FREEZE and negative/refund rows)."""
    from members.utils.combined_programme import payments_linked_to_membership

    qs = payments_linked_to_membership(
        membership, manager=PaymentHistory.all_objects
    ).exclude(payment_type='FREEZE')
    paid = ZERO
    for p in qs:
        amt = _q(p.amount)
        if amt < 0:
            continue  # skip refunds stored as negative
        rem = _q(p.rem_amount)
        net = max(ZERO, amt - rem)
        lines = list(p.invoice_lines.all())
        if len(lines) > 1:
            line_total = sum((_q(line.amount) for line in lines), ZERO)
            mine = sum(
                (_q(line.amount) for line in lines if line.period_id == membership.pk),
                ZERO,
            )
            if line_total > ZERO:
                net = (net * mine / line_total).quantize(Decimal('0.01'))
            else:
                net = ZERO
        elif lines and lines[0].period_id and lines[0].period_id != membership.pk:
            continue
        paid += net
    return paid


def remaining_day_fraction(membership: MemberMembership, as_of: date | None = None) -> Decimal:
    today = as_of or timezone.localdate()
    start = membership.start_date
    end = membership.end_date
    if not start or not end or end < start:
        return Decimal('1')
    total_days = (end - start).days + 1
    if total_days <= 0:
        return Decimal('1')
    if today < start:
        remaining = total_days
    elif today > end:
        remaining = 0
    else:
        remaining = (end - today).days + 1
    return Decimal(remaining) / Decimal(total_days)


def upgrade_credit(membership: MemberMembership, as_of: date | None = None) -> Decimal:
    """Credit toward the new package = current package list price (rack rate).

    Desk expectation (owner): upgrade from a ₹7k plan to ₹11k asks for ₹4k
    (new rack − current rack), not a prorated leftover of amounts already paid.
    Falls back to net paid on the period when no package / rack is on file.
    """
    del as_of  # kept for call-site compatibility; rack credit is not day-prorated
    package = getattr(membership, 'package', None)
    if package is not None:
        rack = _q(getattr(package, 'rack_rate', None))
        if rack > ZERO:
            return rack
    return period_paid_total(membership)


def upgrade_due(
    selected_price: Decimal,
    credit: Decimal,
    discount: Decimal | None = None,
    surcharge: Decimal | None = None,
) -> Decimal:
    """Payable = package − credit − discount + surcharge (floored at 0)."""
    return max(
        ZERO,
        _q(selected_price) - _q(credit) - _q(discount) + _q(surcharge),
    )


def package_membership_type(package: MembershipPackage) -> str:
    if package.program_type == 'PP':
        return 'Personal Programme'
    return 'Gym'


def apply_package_to_membership(
    membership: MemberMembership,
    package: MembershipPackage,
    *,
    grace_days: int | None = None,
) -> dict:
    """Mutate membership fields for the upgraded package; returns before→after notes dict.

    `grace_days` extends the new end date. When omitted, uses the package default
    `upgrade_grace_days` (extra access days after upgrade).
    """
    from datetime import timedelta

    before = {
        'package_id': membership.package_id,
        'package_name': membership.package.name if membership.package_id else None,
        'plan': membership.plan,
        'program_type': membership.program_type,
        'membership_type': membership.membership_type,
        'end_date': membership.end_date.isoformat() if membership.end_date else None,
    }
    start = membership.start_date or timezone.localdate()
    membership.package = package
    membership.plan = package.legacy_plan_label()
    membership.program_type = package.program_type
    membership.membership_type = package_membership_type(package)
    end = package.compute_end_date(start, add_on_days=int(membership.add_on_days or 0))
    if grace_days is None:
        grace_days = int(getattr(package, 'upgrade_grace_days', 0) or 0)
    else:
        grace_days = max(0, int(grace_days))
    if end is not None and grace_days:
        end = end + timedelta(days=grace_days)
    membership.end_date = end
    membership.status = MemberMembership.STATUS_ACTIVE
    after = {
        'package_id': package.pk,
        'package_name': package.name,
        'plan': membership.plan,
        'program_type': membership.program_type,
        'membership_type': membership.membership_type,
        'end_date': membership.end_date.isoformat() if membership.end_date else None,
        'grace_days': grace_days,
    }
    return {'before': before, 'after': after}
