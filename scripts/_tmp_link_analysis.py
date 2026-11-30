import os
import sys
from collections import Counter, defaultdict

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory, PaymentInvoiceLine

# ---- duplicate period groups ----
groups = defaultdict(list)
for mm in MemberMembership.objects.all():
    groups[(mm.member_id, mm.start_date, mm.end_date)].append(mm)

dup_groups = {k: v for k, v in groups.items() if len(v) > 1}
print('dup groups', len(dup_groups))

all_empty = 0
mixed = 0
for key, mms in dup_groups.items():
    counts = [PaymentHistory.objects.filter(period=m).count() for m in mms]
    if sum(counts) == 0:
        all_empty += 1
    else:
        mixed += 1
print('groups where every period has no payment:', all_empty)
print('groups where at least one has payments:', mixed)

# check differing fields inside groups
field_diffs = Counter()
for key, mms in dup_groups.items():
    for fname in ('package_id', 'program_type', 'membership_type', 'status', 'plan', 'trainer_id', 'add_on_days'):
        vals = {getattr(m, fname) for m in mms}
        if len(vals) > 1:
            field_diffs[fname] += 1
print('field diffs across dupe groups', dict(field_diffs))

# ---- unattached payments ----
un = PaymentHistory.objects.filter(period__isnull=True)
print('\nunattached', un.count())
has_lines = un.filter(invoice_lines__isnull=False).distinct().count()
print('unattached having invoice lines', has_lines)
by_type = Counter(un.values_list('payment_type', flat=True))
print('by type', dict(by_type))
yrs = Counter(p.payment_date.year for p in un)
print('by year', dict(sorted(yrs.items())))

# can we match by invoice line -> membership?
lines = PaymentInvoiceLine.objects.filter(payment__period__isnull=True).select_related('payment')
print('\nlines on unattached payments', lines.count())
print('line fields', [f.name for f in PaymentInvoiceLine._meta.fields])
sample = lines.first()
if sample:
    print('sample', sample.payment.invoice_number, sample.payment.amount, sample.line_total if hasattr(sample, 'line_total') else '', )
