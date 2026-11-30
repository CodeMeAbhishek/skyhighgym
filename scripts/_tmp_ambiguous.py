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

EXTRACT = 'artifacts/gymowl-extract/RUN_20261128_170249/normalized/payments.jsonl'
by_invoice = defaultdict(list)
with open(EXTRACT, encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if line:
            r = json.loads(line)
            inv = (r.get('invoice_number') or '').strip()
            if inv:
                by_invoice[inv].append(r)

for p in PaymentHistory.objects.filter(period__isnull=True).select_related('member'):
    cands = by_invoice.get(p.invoice_number or '', [])
    starts = {(c.get('package_start') or '')[:10] for c in cands}
    starts.discard('')
    matches = []
    for s in starts:
        matches.extend(MemberMembership.objects.filter(member_id=p.member_id, start_date=date.fromisoformat(s)))
    uniq = {m.pk: m for m in matches}
    if len(uniq) > 1:
        print(p.invoice_number, p.member.name, p.amount, p.payment_type, 'starts', starts)
        for m in uniq.values():
            print('   mm', m.pk, 'pkg', m.package_id, m.program_type, m.membership_type, m.start_date, m.end_date,
                  '| payments', PaymentHistory.objects.filter(period=m).count())
