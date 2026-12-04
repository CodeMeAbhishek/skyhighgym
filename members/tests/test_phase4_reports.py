"""Phase 4: sales, balance due, expired, attendance reports + export."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import (
    AttendanceRecord,
    Employee,
    Member,
    MemberMembership,
    MembershipPackage,
    PaymentHistory,
)


User = get_user_model()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    EMAIL_HOST_PASSWORD='',
    EMAIL_TIMEOUT=1,
)
class Phase4ReportsTests(TestCase):
    def setUp(self):
        from unittest.mock import patch

        self.user = User.objects.create_superuser('report_admin', 'r@b.com', 'pass')
        self.client = Client()
        with patch('members.signals.send_login_logout_notification_email'):
            self.client.force_login(self.user)

        self.active = Member.objects.create(
            reg_no='R1',
            name='Active Member',
            phone='+919900011122',
        )
        MemberMembership.objects.create(
            member=self.active,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=date.today() - timedelta(days=5),
            end_date=date.today() + timedelta(days=25),
        )
        self.user.first_name = 'Report'
        self.user.last_name = 'Admin'
        self.user.save(update_fields=['first_name', 'last_name'])
        self.payment = PaymentHistory.objects.create(
            member=self.active,
            payment_date=date.today(),
            amount=Decimal('1180.00'),
            rem_amount=Decimal('180.00'),
            payment_type='GYM',
            payment_method='UPI',
            invoice_number='INV-R1',
            cgst_amount=Decimal('90.00'),
            sgst_amount=Decimal('90.00'),
            created_by=self.user,
        )

        self.expired = Member.objects.create(
            reg_no='R2',
            name='Expired Member',
            phone='+919900033344',
        )
        MemberMembership.objects.create(
            member=self.expired,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=date.today() - timedelta(days=60),
            end_date=date.today() - timedelta(days=10),
        )

        AttendanceRecord.objects.create(
            member=self.active,
            date=date.today(),
            status=AttendanceRecord.STATUS_PRESENT,
            notes='punch test',
        )

    def test_sales_report_lists_payment(self):
        resp = self.client.get(reverse('members:report_sales'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Active Member')
        self.assertContains(resp, 'INV-R1')
        self.assertContains(resp, '₹1180.00')

    def _authorize_report_export(self):
        session = self.client.session
        session['report_export_authorized'] = True
        from django.utils import timezone

        session['report_export_auth_time'] = timezone.now().isoformat()
        session.save()

    def test_sales_export_requires_otp_then_downloads(self):
        # Without OTP → redirect to owner OTP step
        resp = self.client.get(reverse('members:report_sales'), {'format': 'xlsx'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/reports/export-otp/', resp.url)

        self._authorize_report_export()
        resp = self.client.get(reverse('members:report_sales'), {'format': 'xlsx'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('spreadsheetml', resp['Content-Type'])
        self.assertTrue(resp['Content-Disposition'].endswith('.xlsx"'))

    def test_sales_export_csv(self):
        self._authorize_report_export()
        resp = self.client.get(reverse('members:report_sales'), {'format': 'csv'})
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode('utf-8')
        self.assertIn('Invoice', body)
        self.assertIn('Discount', body)
        self.assertIn('Package', body)
        self.assertIn('Created By', body)
        self.assertIn('Active Member', body)
        self.assertIn('Report Admin', body)

    def test_staff_cannot_see_or_download_report_exports(self):
        from members.models import Role, UserRole

        staff = User.objects.create_user('desk_staff', password='pass', is_staff=True)
        role, _ = Role.objects.get_or_create(
            name='Desk Sales Export Test',
            defaults={
                'permissions': {
                    'PaymentHistory': {
                        'view': True, 'add': True, 'export': True,
                    },
                    'Member': {'view': True, 'export': True},
                },
            },
        )
        UserRole.objects.get_or_create(user=staff, role=role)
        self.client.force_login(staff)
        page = self.client.get(reverse('members:report_sales'))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, '>Excel<')
        self.assertNotContains(page, 'format=xlsx')
        denied = self.client.get(reverse('members:report_sales'), {'format': 'csv'})
        self.assertEqual(denied.status_code, 403)

    def test_payment_list_shows_staff(self):
        resp = self.client.get(reverse('members:payment_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Staff')
        self.assertContains(resp, 'Created by')
        self.assertContains(resp, 'Report Admin')

    def test_payment_list_filters_by_created_by(self):
        other = User.objects.create_user('other_staff', password='pass')
        PaymentHistory.objects.create(
            member=self.active,
            payment_date=date.today(),
            amount=Decimal('50.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='INV-OTHER',
            created_by=other,
        )
        resp = self.client.get(
            reverse('members:payment_list'),
            {'created_by': str(self.user.pk)},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'INV-R1')
        self.assertNotContains(resp, 'INV-OTHER')

    def test_balance_due_report(self):
        resp = self.client.get(reverse('members:report_balance_due'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Active Member')
        self.assertContains(resp, '₹180.00')
        self.assertContains(resp, 'name="from"')
        self.assertContains(resp, 'name="to"')

    def test_balance_due_date_filter(self):
        PaymentHistory.objects.create(
            member=self.active,
            payment_date=date.today() - timedelta(days=40),
            amount=Decimal('200.00'),
            rem_amount=Decimal('50.00'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='INV-OLD-DUE',
        )
        today = date.today()
        resp = self.client.get(
            reverse('members:report_balance_due'),
            {
                'from': (today - timedelta(days=7)).isoformat(),
                'to': today.isoformat(),
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'INV-R1')
        self.assertNotContains(resp, 'INV-OLD-DUE')

    def test_sales_extra_filters(self):
        pkg = MembershipPackage.objects.create(
            name='PT Pack',
            category=MembershipPackage.CATEGORY_PT,
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('5000.00'),
            base_rate=Decimal('4000.00'),
        )
        trainer = Employee.objects.create(
            name='Coach Filter',
            phone='9900011111',
            job_role=Employee.JOB_PERSONAL_TRAINER,
            is_active=True,
        )
        period = MemberMembership.objects.create(
            member=self.active,
            membership_type='Gym',
            program_type='PP',
            plan='Monthly',
            package=pkg,
            trainer=trainer,
            start_date=date.today() - timedelta(days=2),
            end_date=date.today() + timedelta(days=28),
        )
        self.payment.period = period
        self.payment.save(update_fields=['period'])

        url = reverse('members:report_sales')
        base = {
            'from': (date.today() - timedelta(days=7)).isoformat(),
            'to': date.today().isoformat(),
        }
        resp = self.client.get(url, {**base, 'tax': 'with'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'INV-R1')
        self.assertContains(resp, 'name="tax"')
        self.assertContains(resp, 'name="category"')
        self.assertContains(resp, 'name="created_by"')
        self.assertContains(resp, 'Closed by')

        resp_tax_out = self.client.get(url, {**base, 'tax': 'without'})
        self.assertNotContains(resp_tax_out, 'INV-R1')

        resp_cat = self.client.get(url, {**base, 'category': MembershipPackage.CATEGORY_PT})
        self.assertContains(resp_cat, 'INV-R1')
        resp_cat_miss = self.client.get(
            url, {**base, 'category': MembershipPackage.CATEGORY_GROUP}
        )
        self.assertNotContains(resp_cat_miss, 'INV-R1')

        resp_trainer = self.client.get(url, {**base, 'trainer': str(trainer.pk)})
        self.assertContains(resp_trainer, 'INV-R1')
        # Trainer dropdown uses Employee.trainer_q — owners stay out.
        owner = Employee.objects.create(
            name='Owner Not Trainer',
            phone='9900099999',
            job_role=Employee.JOB_GYM_OWNER,
            is_active=True,
        )
        self.assertContains(resp_trainer, 'Coach Filter')
        self.assertNotContains(resp_trainer, 'Owner Not Trainer')
        self.assertFalse(
            Employee.objects.filter(Employee.trainer_q(), pk=owner.pk).exists()
        )

        resp_staff = self.client.get(url, {**base, 'created_by': str(self.user.pk)})
        self.assertContains(resp_staff, 'INV-R1')

        resp_type = self.client.get(url, {**base, 'type': 'RESALE'})
        self.assertNotContains(resp_type, 'INV-R1')
        self.assertContains(resp_type, 'value="RESALE"')

    def test_expired_report(self):
        resp = self.client.get(reverse('members:report_expired'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Expired Member')
        self.assertNotContains(resp, 'Active Member')
        self.assertContains(resp, 'name="from"')
        self.assertContains(resp, 'name="category"')
        self.assertContains(resp, 'name="trainer"')

    def test_expired_date_and_category_filters(self):
        pkg = MembershipPackage.objects.create(
            name='General Pack',
            category=MembershipPackage.CATEGORY_GENERAL,
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('2000.00'),
            base_rate=Decimal('1500.00'),
        )
        expired_mm = MemberMembership.objects.filter(member=self.expired).first()
        expired_mm.package = pkg
        expired_mm.save(update_fields=['package'])

        today = date.today()
        resp = self.client.get(
            reverse('members:report_expired'),
            {
                'from': (today - timedelta(days=20)).isoformat(),
                'to': today.isoformat(),
            },
        )
        self.assertContains(resp, 'R2')

        resp_miss = self.client.get(
            reverse('members:report_expired'),
            {
                'from': (today - timedelta(days=5)).isoformat(),
                'to': today.isoformat(),
            },
        )
        self.assertNotContains(resp_miss, 'R2')

        resp_cat = self.client.get(
            reverse('members:report_expired'),
            {'category': MembershipPackage.CATEGORY_GENERAL},
        )
        self.assertContains(resp_cat, 'R2')
        resp_cat_miss = self.client.get(
            reverse('members:report_expired'),
            {'category': MembershipPackage.CATEGORY_PT},
        )
        self.assertNotContains(resp_cat_miss, 'R2')

    def test_attendance_report(self):
        resp = self.client.get(reverse('members:report_attendance'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Active Member')
        self.assertContains(resp, 'Present')

    def test_due_membership_report(self):
        today = date.today()
        resp = self.client.get(
            reverse('members:report_due_membership'),
            {'from': today.isoformat(), 'to': (today + timedelta(days=30)).isoformat()},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Due membership')
        self.assertContains(resp, 'Active Member')
        self.assertContains(resp, 'R1')
        self.assertNotContains(resp, 'R2')
        self.assertContains(resp, 'name="category"')
        self.assertContains(resp, 'name="trainer"')

    def test_due_membership_category_and_trainer(self):
        today = date.today()
        pkg = MembershipPackage.objects.create(
            name='Due PT',
            category=MembershipPackage.CATEGORY_PT,
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('4000.00'),
            base_rate=Decimal('3500.00'),
        )
        trainer = Employee.objects.create(
            name='Due Coach',
            phone='9900022222',
            job_role=Employee.JOB_PERSONAL_TRAINER,
            is_active=True,
        )
        mm = MemberMembership.objects.filter(member=self.active).first()
        mm.package = pkg
        mm.assigned_trainer = trainer
        mm.save(update_fields=['package', 'assigned_trainer'])

        url = reverse('members:report_due_membership')
        params = {
            'from': today.isoformat(),
            'to': (today + timedelta(days=30)).isoformat(),
            'category': MembershipPackage.CATEGORY_PT,
            'trainer': str(trainer.pk),
        }
        resp = self.client.get(url, params)
        self.assertContains(resp, 'Active Member')

        params['category'] = MembershipPackage.CATEGORY_GROUP
        resp_miss = self.client.get(url, params)
        self.assertNotContains(resp_miss, 'Active Member')

    def test_due_membership_without_resale(self):
        today = date.today()
        PaymentHistory.objects.create(
            member=self.active,
            payment_date=today,
            amount=Decimal('500.00'),
            rem_amount=Decimal('0'),
            payment_type='RESALE',
            payment_method='CASH',
        )
        url = reverse('members:report_due_membership')
        params = {'from': today.isoformat(), 'to': (today + timedelta(days=30)).isoformat()}
        resp = self.client.get(url, params)
        self.assertContains(resp, 'Active Member')
        params['without_resale'] = 'on'
        resp2 = self.client.get(url, params)
        self.assertNotContains(resp2, 'Active Member')

    def test_due_membership_export_csv(self):
        today = date.today()
        self._authorize_report_export()
        resp = self.client.get(
            reverse('members:report_due_membership'),
            {
                'from': today.isoformat(),
                'to': (today + timedelta(days=30)).isoformat(),
                'format': 'csv',
            },
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode('utf-8')
        self.assertIn('Member', body)
        self.assertIn('Active Member', body)

    def test_report_search_has_live_member_typeahead(self):
        resp = self.client.get(reverse('members:report_expired'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'data-member-live-search="1"')
        self.assertContains(resp, 'data-member-live-enter="submit"')

    def test_report_pagination_respects_per_page(self):
        from django.test import RequestFactory

        from members.utils.report_pagination import (
            DEFAULT_REPORT_PAGE_SIZE,
            paginate_report,
        )

        self.assertEqual(DEFAULT_REPORT_PAGE_SIZE, 5)

        default_req = RequestFactory().get('/reports/')
        _, default_ctx = paginate_report(default_req, list(range(12)))
        self.assertEqual(default_ctx['per_page'], 5)
        self.assertEqual(len(default_ctx['page_obj'].object_list), 5)

        req = RequestFactory().get('/reports/', {'per_page': '10', 'page': '2'})
        page_obj, ctx = paginate_report(req, list(range(25)))
        self.assertEqual(ctx['per_page'], 10)
        self.assertEqual(page_obj.number, 2)
        self.assertEqual(list(page_obj.object_list), list(range(10, 20)))
        self.assertTrue(page_obj.has_other_pages)

        today = date.today()
        resp = self.client.get(
            reverse('members:report_due_membership'),
            {
                'from': today.isoformat(),
                'to': (today + timedelta(days=30)).isoformat(),
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['per_page'], 5)
        self.assertContains(resp, 'Showing')
        self.assertContains(resp, 'name="per_page"')
        self.assertContains(resp, 'onchange="this.form.submit()"')

