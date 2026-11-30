import os
import sys
from decimal import Decimal

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from django.db.models import Sum

from members.models import Member, MemberMembership, PaymentHistory

print('payments', PaymentHistory.objects.count())
print('paid total', PaymentHistory.objects.aggregate(s=Sum('amount'))['s'])
print('members', Member.objects.count())
print('memberships', MemberMembership.objects.count())
print('unattached', PaymentHistory.objects.filter(period__isnull=True).count())
print('zero-amount payments', PaymentHistory.objects.filter(amount=0).count())
print('one-rupee payments', PaymentHistory.objects.filter(amount=1).count())
