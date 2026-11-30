import os
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from members.models import PaymentHistory

for p in PaymentHistory.objects.filter(period__isnull=True).order_by('-payment_date')[:15]:
    print(p.invoice_number, p.member.name, p.payment_date, p.amount, p.rem_amount, p.payment_type)
    for ln in p.invoice_lines.all():
        print('   line', ln.line_no, 'period', ln.period_id, 'pkg', ln.package_id, ln.plan_name,
              '|', ln.start_date, ln.end_date, '| amt', ln.amount, '| prog', ln.program_type)
    # nearby memberships
    for mm in p.member.memberships.order_by('start_date'):
        print('      mm', mm.pk, mm.package_id, mm.start_date, mm.end_date, mm.program_type, mm.status)
