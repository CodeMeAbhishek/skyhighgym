import os
import sys
import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'skyhighgym.settings')
django.setup()

from members.models import Member, MemberMembership, Payment

m = Member.objects.last()
print('Member:', m.first_name, m.last_name)
mem = MemberMembership.objects.filter(member=m).last()
print('Membership:', mem.package.name, 'Start:', mem.start_date, 'End:', mem.end_date)
p = Payment.objects.filter(member=m).last()
print('Payment:', 'Amount:', p.amount, 'Discount:', p.discount_amount, 'Remaining:', p.remaining_amount)
