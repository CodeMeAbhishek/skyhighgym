"""Phase 2: MembershipPackage, registration/renew wiring, invoice tax fields."""

import re
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory
from members.utils.member_create import create_member_from_cleaned_data, next_invoice_number


User = get_user_model()


def _seed_packages():
    gp, _ = MembershipPackage.objects.get_or_create(
        name='Monthly General',
        defaults={
            'category': MembershipPackage.CATEGORY_GENERAL,
            'duration_value': 1,
            'duration_unit': MembershipPackage.UNIT_MONTHS,
            'rack_rate': Decimal('1500.00'),
            'base_rate': Decimal('1500.00'),
            'tax_rate_percent': Decimal('18.00'),
            'program_type': 'GP',
            'sort_order': 20,
            'is_active': True,
        },
    )
    pp, _ = MembershipPackage.objects.get_or_create(
        name='Monthly Personal Training',
        defaults={
            'category': MembershipPackage.CATEGORY_PT,
            'duration_value': 1,
            'duration_unit': MembershipPackage.UNIT_MONTHS,
            'rack_rate': Decimal('5000.00'),
            'base_rate': Decimal('5000.00'),
            'tax_rate_percent': Decimal('18.00'),
            'program_type': 'PP',
            'sort_order': 50,
            'is_active': True,
        },
    )
    return gp, pp


class MembershipPackageModelTests(TestCase):
    def test_compute_end_date_and_tax_split(self):
        gp, _ = _seed_packages()
        start = date(2026, 1, 15)
        self.assertEqual(gp.compute_end_date(start), date(2026, 2, 15))
        self.assertEqual(gp.compute_end_date(start, add_on_days=5), date(2026, 2, 20))
        self.assertEqual(gp.legacy_plan_label(), 'Monthly')
        cgst, sgst = gp.tax_split(Decimal('1180.00'))
        self.assertEqual(cgst + sgst, Decimal('180.00'))


class PackageCreateMemberTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='pkgstaff', password='pass')
        self.gp, self.pp = _seed_packages()

    def _request(self):
        rf = RequestFactory()
        request = rf.post('/members/add/')
        request.user = self.user

        def _get_response(_req):
            return None

        SessionMiddleware(_get_response).process_request(request)
        request.session.save()
        MessageMiddleware(_get_response).process_request(request)
        return request

    def test_create_links_package_and_invoice(self):
        start = date.today()
        cleaned = {
            'name': 'Package Member',
            'phone': '+919700000099',
            'email': None,
            'gender': None,
            'dob': None,
            'aadhaar_number': None,
            'referred_by': None,
            'reg_no_series': 'A',
            'program_selection': 'GP',
            'package': self.gp,
            'package_id': self.gp.pk,
            'membership_plan': 'Monthly',
            'months_duration': None,
            'membership_start_date': start,
            'membership_end_date': None,
            'add_on_days': 0,
            'amount': Decimal('1500.00'),
            'rem_amount': Decimal('0'),
            'payment_method': 'CASH',
            'transaction_id': '',
            'add_pp': False,
        }
        member, _url = create_member_from_cleaned_data(
            self._request(),
            cleaned,
            confirm_device_mapping=True,
        )
        period = member.memberships.filter(membership_type='Gym').first()
        self.assertIsNotNone(period)
        self.assertEqual(period.package_id, self.gp.pk)
        self.assertEqual(period.status, MemberMembership.STATUS_ACTIVE)
        payment = PaymentHistory.objects.filter(member=member, payment_type='GYM').first()
        self.assertIsNotNone(payment)
        self.assertRegex(payment.invoice_number, r'^SHGF/\d{4}-\d{2}/\d+$')
        self.assertIsNotNone(payment.cgst_amount)
        self.assertIsNotNone(payment.sgst_amount)
        self.assertEqual(payment.cgst_amount + payment.sgst_amount, Decimal('228.81'))


class PackageUITests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            username='adminpkg', password='pass', email='a@example.com'
        )
        self.client = Client()
        self.client.force_login(self.user)
        self.gp, _ = _seed_packages()

    @override_settings(SECURE_SSL_REDIRECT=False)
    def test_package_list_requires_membership_package_view(self):
        from members.models import Role, UserRole
        from members.enhanced_permissions import ensure_membership_package_role_permissions

        staff = User.objects.create_user(username='pkgstaff', password='pass')
        role = Role.objects.create(
            name='Pkg No Access',
            permissions={
                'Member': {'view': True, 'add': True},
                'MembershipPackage': {
                    'view': False, 'add': False, 'change': False, 'delete': False,
                },
            },
        )
        UserRole.objects.create(user=staff, role=role)
        ensure_membership_package_role_permissions()
        c = Client()
        c.force_login(staff)
        resp = c.get(reverse('members:package_list'))
        self.assertEqual(resp.status_code, 403)

        role.permissions['MembershipPackage'] = {
            'view': True, 'add': False, 'change': False, 'delete': False,
        }
        role.save(update_fields=['permissions'])
        # Clear per-request cache by re-login
        c.force_login(staff)
        resp = c.get(reverse('members:package_list'))
        self.assertEqual(resp.status_code, 200)
        resp = c.post(reverse('members:package_toggle', args=[self.gp.pk]))
        self.assertEqual(resp.status_code, 403)

    @override_settings(SECURE_SSL_REDIRECT=False)
    def test_package_list_and_toggle(self):
        list_url = reverse('members:package_list')
        resp = self.client.get(list_url)
        self.assertEqual(resp.status_code, 200)
        # GymOWl parity: General Training selected by default (not all categories).
        self.assertEqual(resp.context['category'], MembershipPackage.CATEGORY_GENERAL)
        self.assertContains(resp, 'Monthly General')
        self.assertNotContains(resp, 'Monthly Personal Training')
        self.assertContains(resp, 'Sessions')
        self.assertContains(resp, 'General Training')
        self.assertContains(resp, 'fa-ellipsis-v')
        self.assertContains(resp, 'More actions for')
        self.assertNotContains(resp, 'btn-outline-primary')

        resp = self.client.get(list_url, {'category': MembershipPackage.CATEGORY_GENERAL})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Monthly General')
        resp = self.client.get(list_url, {'category': MembershipPackage.CATEGORY_PT})
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'Monthly General')
        self.assertContains(resp, 'Monthly Personal Training')

        resp = self.client.get(list_url, {'category': 'all'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['category'], '')
        self.assertContains(resp, 'Monthly General')
        self.assertContains(resp, 'Monthly Personal Training')

        resp = self.client.get(list_url, {'q': 'General'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Monthly General')

        toggle_url = reverse('members:package_toggle', args=[self.gp.pk])
        resp = self.client.post(toggle_url)
        self.assertEqual(resp.status_code, 302)
        self.gp.refresh_from_db()
        self.assertFalse(self.gp.is_active)
        # Deactivated row stays on the default list with Activate
        resp = self.client.get(list_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.gp.name)
        self.assertContains(resp, 'Activate')

    def test_invoice_number_sequence(self):
        from members.utils.invoice_series import indian_fy_label

        first = next_invoice_number()
        fy = indian_fy_label()
        self.assertRegex(first, rf'^SHGF/{re.escape(fy)}/\d+$')
        payment = PaymentHistory.objects.create(
            member=Member.objects.create(reg_no='Z9', name='Inv', phone='+919111111111'),
            payment_date=date.today(),
            amount=Decimal('10.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number=first,
        )
        second = next_invoice_number()
        self.assertNotEqual(first, second)
        self.assertRegex(second, rf'^SHGF/{re.escape(fy)}/\d+$')
        self.assertEqual(int(second.rsplit('/', 1)[-1]), int(first.rsplit('/', 1)[-1]) + 1)
        # Deleting a payment must not free / reuse its bill number
        payment.delete()
        third = next_invoice_number()
        self.assertNotEqual(third, first)
        self.assertNotEqual(third, second)
        self.assertEqual(int(third.rsplit('/', 1)[-1]), int(second.rsplit('/', 1)[-1]) + 1)
