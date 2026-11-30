"""Compare live GymOWl payment/membership lists with Sky High Gym. Prints a summary only."""
from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import Member, MemberMembership, PaymentHistory
from members.utils.phone import normalize_member_phone

ROOT = Path('artifacts/gymowl-extract/RUN_20261128_170249/raw/live_compare')


def load_jsonl(name: str) -> list[dict]:
    path = ROOT / name
    rows = []
    if not path.exists():
        return rows
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def money(value) -> Decimal | None:
    if value is None or value == '':
        return None
    text = re.sub(r'[^0-9.\-]', '', str(value))
    if text in {'', '-', '.', '-.'}:
        return None
    return Decimal(text).quantize(Decimal('0.01'))


def parse_date(value):
    text = (value or '').strip()
    for fmt in ('%d %b, %Y', '%d %b %Y', '%d-%m-%Y', '%Y-%m-%d', '%d-%m-%y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def phone_of(raw):
    try:
        return normalize_member_phone(raw)
    except Exception:
        return None


def invoice_key(value: str) -> str:
    return re.sub(r'\s+', '', value or '').upper()


def main():
    payments = load_jsonl('payments.jsonl')
    memberships = load_jsonl('memberships.jsonl')
    print('gymowl_payments', len(payments), 'gymowl_memberships', len(memberships))

    shg_invoices = {}
    for pay in PaymentHistory.objects.exclude(invoice_number='').only('invoice_number', 'amount', 'member_id'):
        shg_invoices[invoice_key(pay.invoice_number)] = pay

    members_by_phone = defaultdict(list)
    for member in Member.objects.only('id', 'name', 'phone', 'reg_no'):
        if member.phone:
            members_by_phone[member.phone].append(member)

    shg_periods = defaultdict(set)
    for mm in MemberMembership.objects.select_related('member').only('start_date', 'end_date', 'member__phone'):
        if mm.member.phone and mm.start_date:
            shg_periods[mm.member.phone].add((mm.start_date, mm.end_date))

    missing_invoices = []
    amount_mismatch = []
    seen_inv = set()
    for row in payments:
        key = invoice_key(row.get('invoice_no') or '')
        if not key or key in seen_inv:
            continue
        seen_inv.add(key)
        paid = money(row.get('paid'))
        existing = shg_invoices.get(key)
        if not existing:
            missing_invoices.append(row)
            continue
        if paid is not None and existing.amount is not None and Decimal(existing.amount).quantize(Decimal('0.01')) != paid:
            amount_mismatch.append((key, str(existing.amount), str(paid), row.get('name')))

    missing_memberships = []
    end_mismatch = []
    for row in memberships:
        phone = phone_of(row.get('mobile'))
        start = parse_date(row.get('start'))
        end = parse_date(row.get('end'))
        if not phone or not start:
            missing_memberships.append({**row, 'reason': 'unparsed'})
            continue
        periods = shg_periods.get(phone) or set()
        if not any(s == start for s, _e in periods):
            missing_memberships.append(row)
            continue
        if end and not any(s == start and e == end for s, e in periods):
            end_mismatch.append((row.get('name'), str(start), str(end), row.get('status')))

    print('unique_invoices', len(seen_inv))
    print('missing_invoices', len(missing_invoices))
    for row in missing_invoices:
        print(' INV', row.get('invoice_no'), row.get('invoice_date'), row.get('name'), row.get('mobile'), row.get('paid'), row.get('balance'), row.get('status'))
    print('amount_mismatch', len(amount_mismatch))
    for item in amount_mismatch[:30]:
        print(' AMT', item)
    print('missing_memberships', len(missing_memberships))
    for row in missing_memberships:
        phone = phone_of(row.get('mobile'))
        print(' MEM', row.get('id'), row.get('name'), row.get('mobile'), row.get('start'), row.get('end'), row.get('status'), row.get('duration'), 'in_shg' if phone in members_by_phone else 'NO_MEMBER')
    print('end_date_mismatch', len(end_mismatch))
    for item in end_mismatch[:40]:
        print(' END', item)


if __name__ == '__main__':
    main()
