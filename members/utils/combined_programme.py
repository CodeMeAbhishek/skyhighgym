"""Combined General + Personal Training sale, receipt, and lifecycle helpers."""

from __future__ import annotations

import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from django.db.models import Q

TWOPLACES = Decimal('0.01')
SUPERSEDED_RE = re.compile(
    r'\[combined-into:(?P<bill>[^\s\]]+)'
    r'(?:\s+amount=(?P<amount>[0-9.]+))?'
    r'(?:\s+date=(?P<date>[0-9-]+))?'
    r'(?:\s+method=(?P<method>[A-Z_]+))?'
    r'(?:\s+bill=(?P<old_bill>[^\s\]]+))?'
    r'\]'
)


def _d(value) -> Decimal:
    if value in (None, ''):
        return Decimal('0.00')
    return Decimal(str(value)).quantize(TWOPLACES, rounding=ROUND_HALF_UP)


def _allocate(payable: Decimal, gp_weight: Decimal, pp_weight: Decimal) -> tuple[Decimal, Decimal]:
    payable = _d(payable)
    gp_weight = max(_d(gp_weight), Decimal('0.00'))
    pp_weight = max(_d(pp_weight), Decimal('0.00'))
    total = gp_weight + pp_weight
    if payable <= 0:
        return Decimal('0.00'), Decimal('0.00')
    if total <= 0:
        return payable, Decimal('0.00')
    gp_line = (payable * gp_weight / total).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    pp_line = (payable - gp_line).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    return gp_line, pp_line


def combined_sale_money(
    *,
    gp_package,
    pp_package,
    amount,
    rem_amount=0,
    pp_amount=None,
    pp_rem_amount=0,
    discount=0,
) -> dict[str, Decimal]:
    """
    Resolve paid / remaining / invoice-line amounts for a GP+PP bill.

    Two POST contracts are accepted:
    - Split lines: amount is the GP line, pp_amount is the PP line (existing tests).
    - Sale sheet: amount is total paid, rem_amount is total remaining, pp_amount is the PP plan amount.
    """
    gp_rack = _d(getattr(gp_package, 'rack_rate', 0))
    pp_rack = _d(getattr(pp_package, 'rack_rate', 0))
    list_total = gp_rack + pp_rack
    discount = min(_d(discount), list_total)
    rack_payable = max(Decimal('0.00'), list_total - discount)

    posted_amount = _d(amount)
    posted_rem = _d(rem_amount)
    posted_pp = None if pp_amount in (None, '') else _d(pp_amount)
    posted_pp_rem = _d(pp_rem_amount)
    posted_rem_total = posted_rem + posted_pp_rem

    split_contract = False
    if posted_pp is not None:
        split_paid = posted_amount + posted_pp
        split_face = split_paid + posted_rem_total
        amount_is_full_payable = abs(posted_amount - rack_payable) <= Decimal('0.05')
        split_matches_face = (
            abs(split_face - rack_payable) <= Decimal('0.05')
            or abs(split_paid - rack_payable) <= Decimal('0.05')
        )
        if split_matches_face and not amount_is_full_payable:
            split_contract = True

    if split_contract:
        if posted_rem_total == 0:
            gp_line = posted_amount
            pp_line = posted_pp or Decimal('0.00')
            paid = gp_line + pp_line
            rem = Decimal('0.00')
        else:
            face = posted_amount + posted_pp + posted_rem_total
            gp_line, pp_line = _allocate(face, gp_rack or posted_amount, pp_rack or posted_pp)
            paid = posted_amount + posted_pp
            rem = posted_rem_total
    else:
        paid = posted_amount
        rem = posted_rem if posted_pp_rem == 0 else posted_rem_total
        face = paid + rem
        if face <= 0:
            face = rack_payable
        gp_line, pp_line = _allocate(face, gp_rack, pp_rack)
        if posted_pp is not None and abs((gp_line + posted_pp) - face) <= Decimal('0.05'):
            pp_line = posted_pp
            gp_line = (face - pp_line).quantize(TWOPLACES, rounding=ROUND_HALF_UP)

    return {
        'gp_line': gp_line,
        'pp_line': pp_line,
        'paid': paid,
        'rem': rem,
    }


def payments_linked_to_membership(membership, *, manager=None):
    """Payments whose main period or any invoice line belongs to this membership."""
    from members.models import PaymentHistory

    qs = manager if manager is not None else PaymentHistory.objects
    return qs.filter(
        Q(period=membership) | Q(invoice_lines__period=membership)
    ).distinct()


def membership_has_other_programme_lines(payment, membership) -> bool:
    return payment.invoice_lines.exclude(period=membership).exclude(period__isnull=True).exists()


def remaining_period_on_payment(payment, membership):
    line = (
        payment.invoice_lines.exclude(period=membership)
        .exclude(period__isnull=True)
        .filter(period__member_id=payment.member_id)
        .select_related('period')
        .order_by('line_no', 'pk')
        .first()
    )
    return getattr(line, 'period', None)


def covering_membership(member):
    """Active/frozen programme with the latest end date, else the latest end date."""
    from members.models import MemberMembership

    qs = MemberMembership.all_objects.filter(
        member=member,
        transferred_to__isnull=True,
        is_suspended=False,
    )
    active = []
    latest = None
    for row in qs:
        try:
            row.refresh_status(save=True)
        except Exception:
            pass
        if latest is None or (
            row.end_date and (latest.end_date is None or row.end_date > latest.end_date)
        ):
            latest = row
        if row.status in (
            MemberMembership.STATUS_ACTIVE,
            MemberMembership.STATUS_FROZEN,
        ):
            active.append(row)
    if active:
        return max(active, key=lambda m: (m.end_date or m.start_date, m.pk))
    return latest


def member_has_active_programme(member) -> bool:
    from members.models import MemberMembership

    for row in MemberMembership.all_objects.filter(
        member=member,
        transferred_to__isnull=True,
        is_suspended=False,
    ):
        try:
            row.refresh_status(save=True)
        except Exception:
            pass
        if row.status in (
            MemberMembership.STATUS_ACTIVE,
            MemberMembership.STATUS_FROZEN,
        ):
            return True
    return False


def latest_programme_end_date(member):
    from members.models import MemberMembership

    latest = None
    for row in MemberMembership.all_objects.filter(
        member=member,
        transferred_to__isnull=True,
    ).only('end_date'):
        if row.end_date and (latest is None or row.end_date > latest):
            latest = row.end_date
    return latest


def is_superseded_payment(payment) -> bool:
    notes = getattr(payment, 'notes', '') or ''
    return '[combined-into:' in notes


def superseded_stamp(
    *,
    surviving_bill: str,
    amount,
    payment_date,
    method: str,
    old_bill: str,
) -> str:
    date_txt = payment_date.isoformat() if hasattr(payment_date, 'isoformat') else str(payment_date or '')
    return (
        f'[combined-into:{surviving_bill} amount={_d(amount)} date={date_txt} '
        f'method={(method or "OTHER").upper()} bill={old_bill}]'
    )


def superseded_log_rows(payment) -> list[dict[str, Any]]:
    """Earlier collections folded onto this bill, oldest first."""
    from members.models import PaymentHistory

    bill = (getattr(payment, 'invoice_number', '') or '').strip()
    if not bill:
        return []
    rows = []
    qs = PaymentHistory.all_objects.filter(
        member_id=payment.member_id,
        notes__contains=f'[combined-into:{bill}',
    ).order_by('payment_date', 'pk')
    for row in qs:
        match = SUPERSEDED_RE.search(row.notes or '')
        amount = _d(match.group('amount') if match and match.group('amount') else row.amount)
        date_txt = ''
        if match and match.group('date'):
            raw = match.group('date')
            try:
                from datetime import date as date_cls
                parsed = date_cls.fromisoformat(raw)
                date_txt = parsed.strftime('%d-%m-%Y')
            except ValueError:
                date_txt = raw
        elif row.payment_date:
            date_txt = row.payment_date.strftime('%d-%m-%Y')
        method = ''
        raw_method = ''
        if match and match.group('method'):
            raw_method = match.group('method')
        elif row.payment_method:
            raw_method = row.payment_method
        if raw_method:
            try:
                from members.utils.payment_splits import METHOD_DISPLAY
                method = METHOD_DISPLAY.get(raw_method, raw_method)
            except Exception:
                method = raw_method
        old_bill = ''
        if match and match.group('old_bill'):
            old_bill = match.group('old_bill')
        else:
            old_bill = (row.invoice_number or '').strip() or f'{row.pk:03d}'
        rows.append(
            {
                'id': row.pk,
                'receipt_no': old_bill,
                'amount': f'{amount:,.2f}',
                'amount_paid': f'{amount:,.2f}',
                'mode': method or '—',
                'date': date_txt,
                'received_by': '',
                'payment': row,
            }
        )
    return rows


def strip_combined_internal_notes(notes: str | None) -> str:
    if not notes:
        return ''
    kept = [
        ln.rstrip()
        for ln in str(notes).splitlines()
        if ln.strip() and '[combined-into:' not in ln
    ]
    return '\n'.join(kept).strip()
