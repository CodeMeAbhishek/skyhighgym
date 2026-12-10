"""Add GymOWl sales that share a bill number and were skipped on import.

Matches an existing Sky High Gym payment by phone, amount, and date.
Anything left over is created. Shared bill numbers get a #2 suffix because
invoice numbers must stay unique. Does not change payments already stored.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, date
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from members.models import (
    Member,
    MemberMembership,
    MembershipPackage,
    PaymentHistory,
    PaymentInvoiceLine,
)
from members.utils.phone import normalize_member_phone

SALES = Path('artifacts/gymowl-extract/RUN_20261128_170249/raw/live_compare/sales.xlsx')
MEMBERSHIPS = Path('artifacts/gymowl-extract/RUN_20261128_170249/raw/live_compare/memberships.xlsx')


def _money(value) -> Decimal:
    if value is None or value == '':
        return Decimal('0.00')
    return Decimal(str(value)).quantize(Decimal('0.01'))


def _date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or '').strip()
    for fmt in ('%d-%m-%Y', '%Y-%m-%d', '%d/%m/%Y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _phone(raw):
    try:
        return normalize_member_phone(raw)
    except Exception:
        return None


def _rows(path: Path) -> list[dict]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    iterator = ws.iter_rows(values_only=True)
    header = [str(c).strip() if c is not None else '' for c in next(iterator)]
    out = []
    for row in iterator:
        if row is None or all(c is None or str(c).strip() == '' for c in row):
            continue
        out.append({header[i]: row[i] if i < len(row) else None for i in range(len(header))})
    wb.close()
    return out


def _is_pt(*parts) -> bool:
    blob = ' '.join(str(p or '') for p in parts).lower()
    return 'personal' in blob


def _method(raw: str) -> str:
    text = (raw or '').lower()
    if 'google' in text or 'upi' in text or 'gpay' in text:
        return 'UPI'
    if 'cash' in text:
        return 'CASH'
    if 'card' in text:
        return 'CARD'
    if 'cheque' in text or 'check' in text:
        return 'CHEQUE'
    if 'online' in text:
        return 'ONLINE'
    if 'bank' in text:
        return 'BANK_TRANSFER'
    return 'OTHER'


def _ptype(row: dict) -> str:
    sale = str(row.get('Sale Types') or '').lower()
    if 'upgrade' in sale:
        return 'UPGRADE'
    if 'resale' in sale:
        return 'RESALE'
    if _is_pt(row.get('Membership Type'), row.get('Plan Name')):
        return 'PP'
    return 'GYM'


class Command(BaseCommand):
    help = 'Backfill GymOWl sales dropped because two sales shared one bill number.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        dry = options['dry_run']
        sales = _rows(SALES)
        memberships = _rows(MEMBERSHIPS)
        members = {}
        for member in Member.all_objects.all():
            if member.phone:
                members.setdefault(member.phone, member)

        periods = defaultdict(list)
        for mm in MemberMembership.all_objects.select_related('member'):
            if mm.member.phone and mm.start_date:
                periods[mm.member.phone].append(mm)

        pays = defaultdict(list)
        for pay in PaymentHistory.all_objects.select_related('member'):
            if pay.member.phone:
                pays[pay.member.phone].append(pay)
        used = defaultdict(set)

        gym_pkg = MembershipPackage.objects.filter(name__iexact='GYM WORKOUT', program_type='GP').first()
        created_mm = 0
        created_pay = 0
        skipped_member = 0

        with transaction.atomic():
            for row in memberships:
                phone = _phone(row.get('Mobile Number'))
                start = _date(row.get('Start Date'))
                end = _date(row.get('End Date'))
                member = members.get(phone) if phone else None
                if not member or not start or not end:
                    if not member:
                        skipped_member += 1
                    continue
                if any(mm.start_date == start for mm in periods[phone]):
                    continue
                pt = _is_pt(row.get('Plan Type'), row.get('Plan Name'))
                try:
                    addon = int(row.get('Add on Days') or 0)
                except (TypeError, ValueError):
                    addon = 0
                status = (
                    MemberMembership.STATUS_EXPIRED
                    if str(row.get('Membership Status') or '').lower() == 'past'
                    else MemberMembership.STATUS_ACTIVE
                )
                mm = MemberMembership(
                    member=member,
                    package=None if pt else gym_pkg,
                    membership_type='Personal Programme' if pt else 'Gym',
                    plan='Custom',
                    program_type='PP' if pt else 'GP',
                    start_date=start,
                    end_date=end,
                    add_on_days=addon,
                    status=status,
                    notes=f"GymOWl membership {row.get('Membership ID')}. {row.get('Plan Name')}.",
                )
                if not dry:
                    mm.save()
                periods[phone].append(mm)
                created_mm += 1

            for row in sales:
                phone = _phone(row.get('Mobile Number'))
                member = members.get(phone) if phone else None
                amount = _money(row.get('Paid Amount'))
                paid_on = _date(row.get('Payment Date'))
                if not member or not paid_on:
                    if not member:
                        skipped_member += 1
                    continue
                match_at = None
                for index, pay in enumerate(pays[phone]):
                    if index in used[phone]:
                        continue
                    same_amount = Decimal(pay.amount or 0).quantize(Decimal('0.01')) == amount
                    close_date = pay.payment_date and abs((pay.payment_date - paid_on).days) <= 3
                    if same_amount and close_date:
                        match_at = index
                        break
                if match_at is not None:
                    used[phone].add(match_at)
                    continue

                ptype = _ptype(row)
                start = _date(row.get('Package Start Date'))
                period = None
                for mm in periods[phone]:
                    if start and mm.start_date != start:
                        continue
                    if ptype == 'PP' and mm.program_type != 'PP':
                        continue
                    if ptype == 'GYM' and mm.program_type != 'GP':
                        continue
                    period = mm
                    break
                bill = re.sub(r'\s+', '', str(row.get('Invoice Number') or '')).upper()
                invoice = self._unique_invoice(bill) if not dry else bill
                note = (
                    f"GymOWl bill {bill or '—'}. {row.get('Sale Types') or ''}. "
                    f"Mode {row.get('Payment Mode') or ''}. "
                    f"Closed by {row.get('Closed By') or ''}."
                ).strip()
                pay = PaymentHistory(
                    member=member,
                    period=period if period and period.pk else None,
                    payment_date=paid_on,
                    invoice_date=_date(row.get('Close Date/Invoice Date')) or paid_on,
                    amount=amount,
                    rem_amount=_money(row.get('Balance Amount')),
                    discount_amount=_money(row.get('Discount')),
                    cgst_amount=_money(row.get('CGST')),
                    sgst_amount=_money(row.get('SGST')),
                    apply_taxes=True,
                    generate_invoice=False,
                    invoice_number=invoice,
                    payment_method=_method(str(row.get('Payment Mode') or '')),
                    payment_type=ptype,
                    notes=note,
                )
                if not dry:
                    pay.save()
                    PaymentInvoiceLine.objects.create(
                        payment=pay,
                        period=pay.period,
                        line_no=1,
                        plan_name=str(row.get('Plan Name') or '')[:120],
                        program_type='PP' if ptype == 'PP' else 'GP',
                        duration_label=str(row.get('Duration') or '')[:64],
                        start_date=start,
                        amount=amount,
                    )
                pays[phone].append(pay)
                used[phone].add(len(pays[phone]) - 1)
                created_pay += 1

            if dry:
                transaction.set_rollback(True)

        self.stdout.write(
            f"memberships_added={created_mm} payments_added={created_pay} "
            f"rows_without_member={skipped_member} dry_run={dry}"
        )

    def _unique_invoice(self, bill: str) -> str:
        if not bill:
            return ''
        if not PaymentHistory.all_objects.filter(invoice_number=bill).exists():
            return bill
        number = 2
        while PaymentHistory.all_objects.filter(invoice_number=f'{bill}#{number}').exists():
            number += 1
        return f'{bill}#{number}'
