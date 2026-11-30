"""Verify renewal screen renders the discount field + payable, and analytics totals."""
import os
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from datetime import date

from django.contrib.auth import get_user_model
from django.test import Client

from members.models import Member, MembershipPackage
from members.utils.membership_analytics import package_analytics_rows

User = get_user_model()
admin = User.objects.filter(is_superuser=True).first()
client = Client()
client.force_login(admin)

member = Member.objects.filter(memberships__isnull=False).order_by('pk').first()
print('member', member.pk, member.name)
resp = client.get(f'/members/{member.pk}/renew/', SERVER_NAME='127.0.0.1')
html = resp.content.decode()
print('renew status', resp.status_code)
for needle in ('id_renewal_discount', 'Total discount', 'listPrice', 'refreshRenewSale'):
    print(' ', needle, needle in html)

resp = client.get(f'/members/{member.pk}/resale/', SERVER_NAME='127.0.0.1')
print('resale status', resp.status_code, 'discount field', 'id_renewal_discount' in resp.content.decode())

rows = package_analytics_rows(date_from=date(2026, 11, 1), date_to=date(2026, 11, 29))
print('nov rows', len(rows))
tot_billed = sum(r['invoice_amount'] for r in rows)
tot_paid = sum(r['paid_amount'] for r in rows)
print('nov billed', tot_billed, 'paid', tot_paid)
for r in rows[:12]:
    print(' ', r['name'], '| sold', r['memberships_sold'], '| invoice', r['invoice_amount'], '| paid', r['paid_amount'])

from members.utils.membership_analytics import period_totals
print('totals', period_totals(rows))

pkg = MembershipPackage.objects.get(pk=15)
print('pkg 15 list price', pkg.base_rate, 'rake', getattr(pkg, 'rake_price', None))

