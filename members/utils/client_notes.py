"""Client-facing payment comments and membership remarks.

Staff Comment fields stay free text. When empty, we stamp short readable
defaults for invoices / membership Remark — not internal credit math.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any


_UPGRADE_TECH_RE = re.compile(
    r'(?i)^\s*Upgraded from\s+.+?\s*→\s*(.+?);\s*credit\s*₹?\s*([\d,.]+)',
)
_BALANCE_TECH_RE = re.compile(
    r'(?i)^\s*Balance payment\s*[—\-–]\s*cleared\s*₹?\s*([\d,.]+)\s*against\s+(\S+)',
)
_TRANSFER_TECH_RE = re.compile(
    r'(?i)^\s*Transfer fee from\s+',
)
_FREEZE_TECH_RE = re.compile(
    r'(?i)^\s*Freeze charge\s*\((.+?)→(.+?)\)\s*$',
)


def _money(value) -> str:
    try:
        amount = Decimal(str(value or 0)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return '0'
    if amount == amount.to_integral_value():
        return f'{amount:,.0f}'
    return f'{amount:,.2f}'


def _package_label(package=None, fallback: str = '') -> str:
    if package is not None:
        name = (getattr(package, 'name', None) or '').strip()
        if name:
            return name
    return (fallback or 'membership').strip() or 'membership'


def upgrade_payment_comment(*, package=None, credit=None, from_label: str = '') -> str:
    """Invoice Comment when staff left Comment blank on upgrade."""
    label = _package_label(package, from_label)
    credit_amt = Decimal(str(credit or 0))
    if credit_amt > 0:
        return (
            f'Membership upgraded to {label}. '
            f'Credit of ₹{_money(credit_amt)} from previous plan applied.'
        )
    return f'Membership upgraded to {label}.'


def upgrade_membership_remark(*, package=None, from_label: str = '') -> str:
    """Memberships table Remark line for an upgrade."""
    label = _package_label(package, from_label)
    return f'Upgraded to {label}'


def transfer_fee_comment(*, from_name: str = '', to_name: str = '') -> str:
    src = (from_name or '').strip()
    dst = (to_name or '').strip()
    if src and dst:
        return f'Membership transfer fee ({src} → {dst})'
    return 'Membership transfer fee'


def freeze_fee_comment(*, start=None, end=None) -> str:
    if start and end:
        try:
            a = start.strftime('%d-%m-%Y')
            b = end.strftime('%d-%m-%Y')
            return f'Membership freeze charge ({a} to {b})'
        except Exception:
            pass
    return 'Membership freeze charge'


def balance_payment_comment(*, amount=None, invoice: str = '', sale_date=None) -> str:
    inv = (invoice or '').strip() or 'previous invoice'
    bits = [f'Balance payment for invoice {inv}']
    if amount is not None:
        bits[0] = f'Balance payment of ₹{_money(amount)} for invoice {inv}'
    if sale_date is not None:
        try:
            bits.append(f'(original sale {sale_date.strftime("%d-%m-%Y")})')
        except Exception:
            pass
    return ' '.join(bits)


def invoice_balance_lead(bill_no: str) -> str:
    bill = (bill_no or '').strip() or 'previous bill'
    return f'Balance payment for bill {bill}'


def invoice_later_dues_note(bill_nos: str) -> str:
    bills = (bill_nos or '').strip() or 'later bills'
    return f'Includes dues collected later (bill {bills})'


# Stamps that are internal only — never print as invoice Comment.
INTERNAL_PAYMENT_NOTES = frozenset({
    'Initial payment on member creation',
    'Initial PP payment on member creation',
    'Payment added during member edit',
    'PP payment on creation',
    'PP payment on renewal',
})


def humanize_payment_notes(notes: str | None) -> str:
    """Turn stored technical auto-notes into client-friendly invoice Comment text."""
    text = (notes or '').strip()
    if not text:
        return ''
    if text in INTERNAL_PAYMENT_NOTES:
        return ''

    lines_out: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line in INTERNAL_PAYMENT_NOTES:
            continue
        m = _UPGRADE_TECH_RE.match(line)
        if m:
            pkg = m.group(1).strip().rstrip(';')
            credit = m.group(2).replace(',', '')
            lines_out.append(
                upgrade_payment_comment(package=None, credit=credit, from_label=pkg)
            )
            continue
        m = _BALANCE_TECH_RE.match(line)
        if m:
            lines_out.append(
                balance_payment_comment(amount=m.group(1).replace(',', ''), invoice=m.group(2))
            )
            continue
        if _TRANSFER_TECH_RE.match(line):
            lines_out.append('Membership transfer fee')
            continue
        m = _FREEZE_TECH_RE.match(line)
        if m:
            a = m.group(1).strip()
            b = m.group(2).strip()
            # Stored as YYYY-MM-DD in freeze helper.
            lines_out.append(f'Membership freeze charge ({a} to {b})')
            continue
        if line.lower().startswith('balance payment against bill'):
            bill = line.split('bill', 1)[-1].strip()
            lines_out.append(invoice_balance_lead(bill))
            continue
        lines_out.append(line)
    return '\n'.join(lines_out).strip()


def humanize_membership_remark_line(line: str) -> str:
    """One membership.notes line → Remark cell text."""
    text = (line or '').strip()
    if not text:
        return ''
    m = _UPGRADE_TECH_RE.match(text)
    if m:
        return upgrade_membership_remark(from_label=m.group(1).strip().rstrip(';'))
    return text


def staff_or_auto(staff_notes: str | None, auto: str) -> str:
    """Prefer staff Comment; otherwise the client-friendly auto line."""
    text = (staff_notes or '').strip()
    return text if text else (auto or '')
