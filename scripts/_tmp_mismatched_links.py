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

by_invoice = defaultdict(list)
with open('artifacts/gymowl-extract/RUN_20261128_170249/normalized/payments.jsonl', encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if line:
            r = json.loads(line)
            inv = (r.get('invoice_number') or '').strip()
            if inv:
                by_invoice[inv].append(r)

mismatch = []
for p in PaymentHistory.objects.filter(period__isnull=False).select_related('member', 'period'):
    rows = by_invoice.get(p.invoice_number or '', [])
    starts = {(r.get('package_start') or '')[:10] for r in rows}
    starts.discard('')
    if not starts:
        continue
    starts = {date.fromisoformat(s) for s in starts}
    if p.period.start_date in starts:
        continue
    # is there another period for this member starting on one of the starts?
    alt = MemberMembership.objects.filter(member_id=p.member_id, start_date__in=starts)
    mismatch.append((p, starts, list(alt)))

print('mismatched links', len(mismatch))
for p, starts, alt in mismatch:
    print(p.invoice_number, p.member.name, '₹', p.amount, p.payment_type,
          '| attached', p.period.start_date, '→ should', sorted(starts),
          '| alt periods', [(m.pk, m.start_date) for m in alt])
