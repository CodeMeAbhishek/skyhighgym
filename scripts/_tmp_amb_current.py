import os
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import MemberMembership, PaymentHistory

for pk in (64, 65, 633, 709, 773, 1632, 855, 1074, 868, 1095):
    mm = MemberMembership.objects.get(pk=pk)
    pays = PaymentHistory.objects.filter(period=mm)
    print(pk, mm.member.name, mm.package_id, mm.start_date, mm.end_date, '| pays',
          [(p.invoice_number, str(p.amount), str(p.rem_amount), p.payment_type) for p in pays])
