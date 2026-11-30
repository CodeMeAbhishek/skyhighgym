import os
import sys
from datetime import date
from decimal import Decimal

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory
from members.utils.membership_analytics import package_analytics_rows

rows = package_analytics_rows(date_from=date(2026, 11, 1), date_to=date(2026, 11, 29))
for r in rows:
    print(r['package_id'], '|', r['name'], '|', r['duration'], '| sold', r['memberships_sold'],
          '| invoice', r['invoice_amount'], '| paid', r['paid_amount'])

print('\n-- zero-invoice memberships in Nov --')
for r in rows:
    if r['invoice_amount'] == 0 and r['memberships_sold']:
        qs = MemberMembership.objects.filter(
            package_id=r['package_id'], start_date__gte=date(2026, 11, 1), start_date__lte=date(2026, 11, 29)
        )
        for mm in qs:
            pays = PaymentHistory.objects.filter(period=mm)
            print(mm.member.name, mm.member.reg_no, mm.start_date, mm.end_date,
                  '| pays', [(p.invoice_number, p.amount, p.rem_amount, p.payment_type) for p in pays])
            other = PaymentHistory.objects.filter(member=mm.member, period__isnull=True).order_by('-payment_date')[:3]
            print('   unattached', [(p.invoice_number, str(p.amount), str(p.rem_amount), p.payment_date) for p in other])
