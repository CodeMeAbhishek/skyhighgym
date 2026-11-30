"""Analyse how many unattached payments can be linked via GymOWl extract package_start."""
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import date

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory

EXTRACT = 'artifacts/gymowl-extract/RUN_20261128_170249/normalized/payments.jsonl'

rows = []
with open(EXTRACT, encoding='utf-8') as fh:
    for line in fh:
        line = line.strip()
        if line:
            rows.append(json.loads(line))
print('extract rows', len(rows))

by_invoice = defaultdict(list)
for r in rows:
    inv = (r.get('invoice_number') or '').strip()
    if inv:
        by_invoice[inv].append(r)

un = PaymentHistory.objects.filter(period__isnull=True)
stats = Counter()
plan = []
for p in un.select_related('member'):
    cands = by_invoice.get(p.invoice_number or '', [])
    if not cands:
        stats['no_extract_row'] += 1
        continue
    starts = {(c.get('package_start') or '')[:10] for c in cands}
    starts.discard('')
    if not starts:
        stats['no_package_start'] += 1
        continue
    if len(starts) > 1:
        stats['multi_start'] += 1
    matches = []
    for s in starts:
        try:
            d = date.fromisoformat(s)
        except ValueError:
            continue
        mms = list(MemberMembership.objects.filter(member_id=p.member_id, start_date=d))
        matches.extend(mms)
    uniq = {m.pk: m for m in matches}
    if len(uniq) == 1:
        stats['unique_match'] += 1
        plan.append((p.pk, next(iter(uniq.values())).pk))
    elif len(uniq) == 0:
        stats['no_membership_on_start'] += 1
    else:
        stats['ambiguous_multi_membership'] += 1

print(dict(stats))
print('planned links', len(plan))

# total payments attached
print('attached', PaymentHistory.objects.filter(period__isnull=False).count(),
      'unattached', un.count())
