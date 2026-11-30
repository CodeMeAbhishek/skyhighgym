import os
import sys
from collections import Counter
from decimal import Decimal

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory, PaymentInvoiceLine

stats = Counter()
examples = []
for p in PaymentHistory.objects.filter(period__isnull=True).select_related('member'):
    lines = list(p.invoice_lines.all())
    periods = {ln.period_id for ln in lines if ln.period_id}
    if not lines:
        stats['no_lines'] += 1
        continue
    if len(periods) == 1:
        pid = periods.pop()
        mm = MemberMembership.objects.filter(pk=pid).first()
        if mm and mm.member_id == p.member_id:
            stats['unique_period_ok'] += 1
            if len(examples) < 15:
                examples.append((p.invoice_number, p.member.name, str(p.amount), mm.start_date, mm.end_date, p.payment_date))
        else:
            stats['unique_period_wrong_member'] += 1
    elif len(periods) == 0:
        stats['lines_without_period'] += 1
    else:
        stats['multiple_periods'] += 1

print(dict(stats))
print('examples of resolvable:')
for e in examples:
    print('  ', e)

# For lines without a period, can we match by member+package+dates?
cand_ok = 0
cand_none = 0
for p in PaymentHistory.objects.filter(period__isnull=True):
    lines = list(p.invoice_lines.all())
    if any(ln.period_id for ln in lines) or not lines:
        continue
    ln = lines[0]
    qs = MemberMembership.objects.filter(member_id=p.member_id, package_id=ln.package_id)
    if ln.start_date:
        qs = qs.filter(start_date=ln.start_date)
    if qs.count() == 1:
        cand_ok += 1
    else:
        cand_none += 1
print('date+package match unique:', cand_ok, 'unresolved:', cand_none)
