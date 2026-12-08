"""Membership Analytics: package-tier aggregation + page/export."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory
from members.utils.membership_analytics import package_analytics_rows, previous_period


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class MembershipAnalyticsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('ma_admin', 'ma@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)

        self.pkg = MembershipPackage.objects.create(
            name='Monthly General',
            category=MembershipPackage.CATEGORY_GENERAL,
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('1500.00'),
            base_rate=Decimal('1500.00'),
            tax_rate_percent=Decimal('18.00'),
            program_type='GP',
            is_active=True,
        )
        self.member = Member.objects.create(
            reg_no='MA1',
            name='Analytics Member',
            phone='+919911122233',
        )
        start = date.today().replace(day=1)
        self.period = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            package=self.pkg,
            start_date=start,
            end_date=start + timedelta(days=30),
        )
        PaymentHistory.objects.create(
            member=self.member,
            period=self.period,
            payment_date=start,
            amount=Decimal('1500.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='UPI',
            invoice_number='INV-MA1',
        )

    def test_rows_aggregate_package(self):
        start = date.today().replace(day=1)
        rows = package_analytics_rows(date_from=start, date_to=date.today())
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['name'], 'Monthly General')
        self.assertEqual(rows[0]['memberships_sold'], 1)
        self.assertEqual(rows[0]['invoice_amount'], Decimal('1500.00'))
        self.assertEqual(rows[0]['paid_amount'], Decimal('1500.00'))

    def test_previous_period_same_span(self):
        prev_from, prev_to = previous_period(date(2026, 11, 1), date(2026, 11, 24))
        self.assertEqual(prev_from, date(2026, 10, 8))
        self.assertEqual(prev_to, date(2026, 10, 31))

    def test_page_renders(self):
        resp = self.client.get(reverse('members:membership_analytics'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Membership Analytics')
        self.assertContains(resp, 'Monthly General')
        self.assertContains(resp, 'General Training')
        self.assertContains(resp, 'Collection rate')
        self.assertContains(resp, 'Top package this period')
        self.assertContains(resp, 'Last 30 days')

    def test_export_csv_requires_owner_otp(self):
        # Superuser sees buttons but must pass OTP before stream
        page = self.client.get(reverse('members:membership_analytics'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'CSV')
        denied = self.client.get(
            reverse('members:membership_analytics'),
            {'format': 'csv'},
        )
        self.assertEqual(denied.status_code, 302)
        self.assertIn('/reports/export-otp/', denied.url)

        from django.utils import timezone

        session = self.client.session
        session['report_export_authorized'] = True
        session['report_export_auth_time'] = timezone.now().isoformat()
        session.save()
        resp = self.client.get(
            reverse('members:membership_analytics'),
            {'format': 'csv'},
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode('utf-8')
        self.assertIn('Package Name', body)
        self.assertIn('Monthly General', body)

    def test_staff_cannot_see_or_download_analytics_export(self):
        from members.enhanced_permissions import (
            _JOB_ROLE_PERMISSIONS,
            assign_role_for_employee,
            force_sync_job_role_permissions,
            seed_job_role_roles,
        )
        from members.models import Employee

        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))
        staff = User.objects.create_user(
            'ma_staff', email='ma_staff@test.com', password='pass', is_staff=True,
        )
        emp = Employee.objects.create(
            name='MA Staff',
            phone='+919911100001',
            email='ma_staff@test.com',
            job_roles=[Employee.JOB_SALES_CONSULTANT],
            user=staff,
        )
        assign_role_for_employee(emp)
        self.client.force_login(staff)
        page = self.client.get(reverse('members:membership_analytics'))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'format=csv')
        self.assertNotContains(page, '>CSV<')
        denied = self.client.get(
            reverse('members:membership_analytics'),
            {'format': 'csv'},
        )
        self.assertEqual(denied.status_code, 403)
