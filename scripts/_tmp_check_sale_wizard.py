"""Render the add-member payment step and verify the discount calculator fields."""
import os
import sys
from decimal import Decimal

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from django.contrib.auth import get_user_model
from django.test import Client

from members.models import MembershipPackage

User = get_user_model()
admin = User.objects.filter(is_superuser=True).first()
print('admin', admin.username if admin else None)

pkg = MembershipPackage.objects.get(name='GYM WORKOUT', duration_value=12, program_type='GP')
print('package', pkg.pk, pkg.name, pkg.base_rate)

client = Client()
client.force_login(admin)
session = client.session
session['member_registration'] = {
    'step': 'payment',
    'values': {
        'first_name': 'Sale',
        'last_name': 'Check',
        'phone': '+919000011122',
        'gender': 'male',
        'dob': '1990-01-01',
        'package': str(pkg.pk),
        'package_id': pkg.pk,
        'suggested_amount': str(pkg.base_rate),
        'membership_start_date': '2026-11-29',
        'membership_end_date': '2027-11-29',
        'program_selection': 'GP',
        'membership_plan': 'Annual',
    },
}
session.save()

resp = client.get('/members/add/', SERVER_NAME='127.0.0.1')
html = resp.content.decode()
print('status', resp.status_code)
for needle in ('id_discount_amount', 'saleListTotal', 'salePayable', 'Selected plans total', 'Total discount'):
    print(needle, needle in html)
start = html.find('saleCalculator')
print(html[start - 100:start + 900] if start > -1 else 'calculator block missing')

# Submit a huge discount to confirm validation blocks it.
resp2 = client.post('/members/add/', SERVER_NAME='127.0.0.1', data={
    'discount_amount': '99999',
    'amount': '1.00',
    'rem_amount': '0.00',
    'payment_method': 'CASH',
})
print('over-discount status', resp2.status_code)
print('blocked message', 'Discount cannot be more than the package price.' in resp2.content.decode())

# Valid case: 18000 - 17999 = 1 payable.
resp3 = client.post('/members/add/', SERVER_NAME='127.0.0.1', data={
    'discount_amount': '17999',
    'amount': '1.00',
    'rem_amount': '0.00',
    'payment_method': 'CASH',
})
print('valid status', resp3.status_code, 'redirect', resp3.get('Location'))
session = client.session
print('stored discount', session.get('member_registration', {}).get('values', {}).get('discount_amount'))
print('stored amount', session.get('member_registration', {}).get('values', {}).get('amount'))

