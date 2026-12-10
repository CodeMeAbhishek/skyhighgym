"""Helpers for PaymentInvoiceLine creation and invoice face context rows."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from django.db import transaction


def _program_label(program_type: str, membership_type: str = '') -> str:
    if program_type == 'PP' or membership_type == 'Personal Programme':
        return 'Personal Programme (PP)'
    return 'General Programme (GP)'


def _duration_from_package(package) -> str:
    if not package:
        return ''
    unit = (package.duration_unit or 'MONTHS').upper()
    val = int(package.duration_value or 0)
    if unit == 'DAYS':
        return f'{val} Day' if val == 1 else f'{val} Days'
    if unit == 'WEEKS':
        return f'{val} Week' if val == 1 else f'{val} Weeks'
    return f'{val} Month' if val == 1 else f'{val} Months'


def line_spec_from_period(
    *,
    period,
    amount,
    package=None,
    line_no: int = 1,
) -> dict[str, Any]:
    """Build a dict suitable for create_invoice_lines / context."""
    pkg = package or getattr(period, 'package', None)
    program_type = getattr(period, 'program_type', '') or ''
    membership_type = getattr(period, 'membership_type', '') or ''
    if not program_type:
        program_type = 'PP' if membership_type == 'Personal Programme' else 'GP'
    plan_name = ''
    sessions = None
    duration = ''
    if pkg is not None:
        plan_name = (pkg.name or '').strip()
        duration = _duration_from_package(pkg)
        if getattr(pkg, 'session_limit', None) is not None:
            sessions = int(pkg.session_limit)
    if not plan_name:
        plan_name = (getattr(period, 'plan', None) or '').strip()
    if not duration and period and period.start_date and period.end_date:
        days = (period.end_date - period.start_date).days
        if days <= 1:
            duration = '1 Day'
        elif days < 28:
            duration = f'{days} Days'
        else:
            months = max(1, round(days / 30))
            duration = '1 Month' if months == 1 else f'{months} Months'
    return {
        'line_no': line_no,
        'period': period,
        'package': pkg,
        'plan_name': plan_name,
        'program_type': program_type,
        'program_label': _program_label(program_type, membership_type),
        'duration_label': duration,
        'sessions': sessions,
        'start_date': getattr(period, 'start_date', None),
        'end_date': getattr(period, 'end_date', None),
        'amount': Decimal(str(amount or 0)),
    }


@transaction.atomic
def create_invoice_lines(payment, specs: list[dict[str, Any]]) -> list:
    """Replace existing lines on payment with specs (dicts from line_spec_from_period)."""
    from members.models import PaymentInvoiceLine

    payment.invoice_lines.all().delete()
    created = []
    for i, spec in enumerate(specs, start=1):
        created.append(
            PaymentInvoiceLine.objects.create(
                payment=payment,
                period=spec.get('period'),
                package=spec.get('package'),
                line_no=int(spec.get('line_no') or i),
                plan_name=(spec.get('plan_name') or '')[:120],
                program_type=(spec.get('program_type') or '')[:2],
                program_label=(spec.get('program_label') or '')[:64],
                duration_label=(spec.get('duration_label') or '')[:64],
                sessions=spec.get('sessions'),
                start_date=spec.get('start_date'),
                end_date=spec.get('end_date'),
                amount=Decimal(str(spec.get('amount') or 0)),
            )
        )
    return created


def line_spec_for_fee(
    *,
    payment,
    label: str,
    line_no: int = 1,
) -> dict[str, Any]:
    """One-line fee invoice (freeze / transfer) — not a membership plan row."""
    period = getattr(payment, 'period', None)
    return {
        'line_no': line_no,
        'period': period,
        'package': None,
        'plan_name': (label or 'Fee')[:120],
        'program_type': getattr(period, 'program_type', '') or 'GP',
        'program_label': (label or 'Fee')[:64],
        'duration_label': '—',
        'sessions': None,
        'start_date': getattr(payment, 'payment_date', None) or getattr(payment, 'invoice_date', None),
        'end_date': None,
        'amount': Decimal(str(getattr(payment, 'amount', 0) or 0)),
    }


def ensure_single_line_for_payment(payment) -> None:
    """If payment has no lines and has a period, create one synthetic line.

    Never synthesize a membership plan line for fees, refunds, or dues receipts.
    Skip when a newer sale/upgrade exists on the same period — synthesizing from
    the live membership would stamp upgraded dates onto a historical bill.
    """
    if not payment or not getattr(payment, 'pk', None):
        return
    if payment.invoice_lines.exists():
        return
    if getattr(payment, 'refers_to_id', None) or getattr(payment, 'clears_payment_id', None):
        return
    ptype = (getattr(payment, 'payment_type', None) or '').upper()
    if ptype in ('FREEZE', 'TRANSFER'):
        label = 'Freeze charge' if ptype == 'FREEZE' else 'Transfer fee'
        create_invoice_lines(payment, [line_spec_for_fee(payment=payment, label=label)])
        return
    period = payment.period
    if not period:
        return
    try:
        from members.models import PaymentHistory

        newer_sale = (
            PaymentHistory.all_objects.filter(
                period_id=period.pk,
                pk__gt=payment.pk,
                refers_to__isnull=True,
                clears_payment__isnull=True,
            )
            .exclude(payment_type__in=('FREEZE', 'TRANSFER'))
            .exists()
        )
        if newer_sale:
            return
    except Exception:
        pass
    create_invoice_lines(
        payment,
        [line_spec_from_period(period=period, amount=payment.amount, line_no=1)],
    )


def context_rows_from_payment(payment, *, member_reg_no: str = '', sac_code: str = '') -> list[dict]:
    """Serialize PaymentInvoiceLine rows for _invoice_document.html."""
    lines = list(
        payment.invoice_lines.select_related('period', 'package').order_by('line_no', 'pk')
    )
    if not lines:
        return []
    sac = (sac_code or '').strip() or '—'
    rows = []
    for line in lines:
        amt = Decimal(str(line.amount or 0))
        amt_fmt = f'{amt:,.0f}' if amt == amt.to_integral_value() else f'{amt:,.2f}'
        # Plan Name is its own GymOWl column; Particulars stays Reg / description only.
        plan_name = (line.plan_name or '').strip() or (line.program_label or '').strip() or '—'
        particulars = f'Reg. No - {member_reg_no}' if member_reg_no else '—'
        start_cell = (
            line.start_date.strftime('%d-%m-%Y') if line.start_date else ''
        )
        end_cell = line.end_date.strftime('%d-%m-%Y') if line.end_date else ''
        sessions_cell = str(line.sessions) if line.sessions is not None else '—'
        # GymOWl plan-table ID ≈ membership/period id; fall back to package pk.
        if line.period_id:
            plan_id = str(line.period_id)
        elif line.package_id:
            plan_id = str(line.package_id)
        else:
            plan_id = '—'
        rows.append(
            {
                'num': line.line_no,
                'plan_id': plan_id,
                'plan_name': plan_name,
                'particulars': particulars,
                'duration': line.duration_label or '—',
                'sessions': sessions_cell,
                'start_date': start_cell,
                'end_date': end_cell,
                'sac': sac,
                'rate': amt_fmt,
                'amount': amt_fmt,
            }
        )
    return rows


def sum_tax_for_specs(specs: list[dict[str, Any]], *, apply_taxes: bool = False) -> tuple[Optional[Decimal], Optional[Decimal]]:
    """GST removed from product — always return no tax (DB columns unused)."""
    return None, None


def rack_list_total(specs: list[dict[str, Any]], charged_total: Decimal) -> Decimal:
    """Sum package rack/base rates for Selected Plans Total footer."""
    total = Decimal('0.00')
    found = False
    for spec in specs:
        pkg = spec.get('package')
        if pkg is None:
            continue
        for candidate in (getattr(pkg, 'rack_rate', None), getattr(pkg, 'base_rate', None)):
            if candidate is None:
                continue
            try:
                cand = Decimal(str(candidate))
            except Exception:
                continue
            if cand > 0:
                total += cand
                found = True
                break
    if found:
        return total
    return Decimal(str(charged_total or 0))
