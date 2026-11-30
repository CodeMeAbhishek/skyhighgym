import os
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import Member, MemberMembership, PaymentHistory

for inv in ('SHGF/2026-27/300', 'SHGF/2026-27/184', 'SHGF/2026-27/129', 'SHGF/2026-27/47'):
    p = PaymentHistory.objects.filter(invoice_number=inv).first()
    print(inv, '→', (p.member.name, p.payment_date, p.amount, p.rem_amount, p.period_id) if p else 'MISSING')
    if p and '#' in inv:
        pass

for inv in ('SHGF/2026-27/184#2', 'SHGF/2026-27/129#2', 'SHGF/2026-27/47#2'):
    p = PaymentHistory.objects.filter(invoice_number=inv).first()
    print(inv, '→', (p.member.name, p.payment_date, p.amount, p.rem_amount, p.period_id) if p else 'MISSING')

m = Member.objects.filter(reg_no='A425').first()
print('\nSubin', m.pk if m else None, m.name if m else '')
if m:
    for mm in m.memberships.all():
        print(' mm', mm.pk, mm.start_date, mm.end_date, mm.package_id, 'pays', list(mm.payments.values_list('invoice_number', 'amount')))
    print(' pays', list(m.payments.values_list('invoice_number', 'amount', 'payment_date', 'period_id')))
