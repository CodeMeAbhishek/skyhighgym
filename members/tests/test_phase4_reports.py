"""Phase 4: sales, balance due, expired, attendance reports + export."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import AttendanceRecord, Member, MemberMembership, PaymentHistory


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class Phase4ReportsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('report_admin', 'r@b.com', 'pass')
        self.client = Client()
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

    def test_sales_export_xlsx(self):
        resp = self.client.get(reverse('members:report_sales'), {'format': 'xlsx'})
        self.assertEqual(resp.status_code, 200)
        self.assertIn(
            'spreadsheetml',
            resp['Content-Type'],
        )
        self.assertTrue(resp['Content-Disposition'].endswith('.xlsx"'))

    def test_sales_export_csv(self):
        resp = self.client.get(reverse('members:report_sales'), {'format': 'csv'})
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode('utf-8')
        self.assertIn('Invoice', body)
        self.assertIn('Discount', body)
        self.assertIn('Package', body)
        self.assertIn('Created By', body)
        self.assertIn('Active Member', body)
        self.assertIn('Report Admin', body)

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

    def test_expired_report(self):
        resp = self.client.get(reverse('members:report_expired'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Expired Member')
        self.assertNotContains(resp, 'Active Member')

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

