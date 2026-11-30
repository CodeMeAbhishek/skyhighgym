"""Confirm Add Member payment step has the GymOWl-style discount calculator wired."""
import os
import re
import sys

import django

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
django.setup()

from django.contrib.auth import get_user_model
from django.test import Client

from members.models import MembershipPackage

User = get_user_model()
admin = User.objects.filter(is_superuser=True).first()
pkg = MembershipPackage.objects.get(pk=15)

client = Client()
client.force_login(admin)
session = client.session
session['member_registration'] = {
    'step': 'payment',
    'values': {
        'first_name': 'Discount',
        'last_name': 'Check',
        'phone': '+919000099988',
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

html = client.get('/members/add/', SERVER_NAME='127.0.0.1').content.decode()
assert 'id_discount_amount' in html
assert 'salePayable' in html
assert '₹18000.00' in html or '₹18000' in html

# JS must subtract discount from list total
assert 'listTotal - discount' in html or 'listTotal - discount' in html.replace(' ', '')
assert re.search(r"discountEl\.addEventListener\(['\"]input['\"]", html)

# Server accepts ₹17,999 discount on ₹18,000 package
resp = client.post(
    '/members/add/',
    SERVER_NAME='127.0.0.1',
    data={
        'discount_amount': '17999',
        'amount': '1.00',
        'rem_amount': '0.00',
        'payment_method': 'CASH',
    },
)
assert resp.status_code == 302, resp.status_code
values = client.session['member_registration']['values']
assert str(values['discount_amount']) in ('17999', '17999.00', '17999.0')
assert str(values['amount']) in ('1.00', '1', '1.0')
assert client.session['member_registration']['step'] == 'device'
print('PASS: Add Member payment accepts ₹18,000 − ₹17,999 → payable ₹1 and advances to device step')

# Renewal / resale screens expose the same discount field
member_pk = 58
renew = client.get(f'/members/{member_pk}/renew/', SERVER_NAME='127.0.0.1').content.decode()
resale = client.get(f'/members/{member_pk}/resale/', SERVER_NAME='127.0.0.1').content.decode()
assert 'id_renewal_discount' in renew and 'refreshRenewSale' in renew
assert 'id_renewal_discount' in resale
print('PASS: Renewal + Resale expose Total discount and live payable refresh')
