import os
import sys
from collections import Counter

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory

total = PaymentHistory.objects.count()
unattached = PaymentHistory.objects.filter(period__isnull=True)
print('payments total', total, 'unattached', unattached.count())
print('unattached amount', sum(p.amount for p in unattached))

# duplicates: same member + same start/end
dupes = Counter()
for mm in MemberMembership.objects.all().only('member_id', 'start_date', 'end_date', 'package_id'):
    dupes[(mm.member_id, mm.start_date, mm.end_date)] += 1
bad = {k: v for k, v in dupes.items() if v > 1}
print('duplicate period keys', len(bad))
for (member_id, start, end), n in list(bad.items())[:20]:
    mms = MemberMembership.objects.filter(member_id=member_id, start_date=start, end_date=end)
    print(member_id, mms[0].member.name, start, end, 'x', n,
          [(m.pk, m.package_id, m.program_type, m.status) for m in mms],
          [PaymentHistory.objects.filter(period=m).count() for m in mms])
