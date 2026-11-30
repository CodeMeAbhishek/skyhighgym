import json
from collections import defaultdict
from datetime import date

import os
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory

BASE = 'artifacts/gymowl-extract/RUN_20261128_170249/normalized/payments.jsonl'
rows = []
with open(BASE, encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if line:
            rows.append(json.loads(line))
by_inv = defaultdict(list)
for r in rows:
    by_inv[(r.get('invoice_number') or '').strip()].append(r)

amb = []
for p in PaymentHistory.objects.filter(period__isnull=True).select_related('member'):
    cands = by_inv.get(p.invoice_number or '', [])
    starts = {(c.get('package_start') or '')[:10] for c in cands}
    starts.discard('')
    mms = []
    for s in starts:
        mms.extend(MemberMembership.objects.filter(member_id=p.member_id, start_date=date.fromisoformat(s)))
    uniq = {m.pk: m for m in mms}
    if len(uniq) > 1:
        amb.append((p, uniq, cands))

print('ambiguous payments', len(amb))
for p, uniq, cands in amb:
    print('\n', p.invoice_number, p.member.name, 'billed', p.amount + p.rem_amount, 'type', p.payment_type)
    print('   extract rows:', [(c['invoice_number'], c['plan_name'], c['package_start'], c['paid_amount'], c['invoice_amount'], c['sale_type']) for c in cands])
    print('   memberships:', [(m.pk, m.package.name if m.package else None, m.start_date, m.end_date) for m in uniq.values()])
