import json
import os
import sys
from collections import defaultdict
from datetime import date

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory

lo, hi = date(2026, 11, 1), date(2026, 11, 29)
mms = MemberMembership.objects.filter(start_date__gte=lo, start_date__lte=hi).select_related('member', 'package')
print('nov periods', mms.count())
tot_billed = tot_paid = 0
no_pay = []
for mm in mms:
    pays = list(PaymentHistory.objects.filter(period=mm, refers_to__isnull=True))
    billed = sum((p.amount or 0) + (p.rem_amount or 0) for p in pays)
    paid = sum(p.amount or 0 for p in pays)
    tot_billed += billed
    tot_paid += paid
    if not pays:
        no_pay.append(mm)
print('sum billed', tot_billed, 'paid', tot_paid)
for mm in no_pay:
    print(' no pay:', mm.pk, mm.member.name, mm.member.reg_no, mm.start_date, mm.end_date,
          mm.package.name if mm.package else None)

# extract window
rows = []
with open('artifacts/gymowl-extract/RUN_20261128_170249/normalized/payments.jsonl', encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if line:
            r = json.loads(line)
            if r.get('package_start') and lo <= date.fromisoformat(r['package_start'][:10]) <= hi:
                rows.append(r)
print('extract rows', len(rows))
ours = set()
for mm in mms:
    for p in PaymentHistory.objects.filter(period=mm):
        ours.add(p.invoice_number)
print('extract invoices not linked:', [r['invoice_number'] for r in rows if r['invoice_number'] not in ours])
print('our invoices not in extract:', sorted(ours - {r['invoice_number'] for r in rows}))
