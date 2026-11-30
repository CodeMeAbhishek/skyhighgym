import os
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import Member, MemberMembership, PaymentHistory

m = Member.objects.filter(name__icontains='Varun Mishra').first()
print(m.pk, m.name)
for mm in m.memberships.order_by('start_date'):
    pays = list(PaymentHistory.objects.filter(period=mm).values_list('invoice_number', 'amount', 'payment_date'))
    print(' mm', mm.pk, mm.package_id, mm.start_date, mm.end_date, mm.status, mm.notes, pays)
print('unlinked pays', list(m.payments.filter(period__isnull=True).values_list('invoice_number', 'amount')))
