"""PaymentHistory.created_by is stamped on create and shown in UI/exports."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.excel_utils import generate_excel_file
from members.models import Member, PaymentHistory
from openpyxl import load_workbook


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class PaymentCreatedByTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('pay_staff', 'pay@test.com', 'pass')
        self.user.first_name = 'Pay'
        self.user.last_name = 'Staff'
        self.user.save(update_fields=['first_name', 'last_name'])
        self.client = Client()
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            reg_no='CB1',
            name='Created By Member',
            phone='+919911122233',
        )

    def test_add_payment_stamps_created_by(self):
        url = reverse('members:add_payment', kwargs={'pk': self.member.pk})
        resp = self.client.post(
            url,
            {
                'payment_date': date.today().isoformat(),
                'amount': '500.00',
                'rem_amount': '0',
                'payment_type': 'GYM',
                'payment_method': 'CASH',
                'transaction_id': '',
                'notes': 'staff track test',
            },
        )
        self.assertIn(resp.status_code, (200, 302))
        pay = PaymentHistory.objects.filter(member=self.member).latest('pk')
        self.assertEqual(pay.created_by_id, self.user.pk)

    def test_member_detail_shows_staff(self):
        PaymentHistory.objects.create(
            member=self.member,
            payment_date=date.today(),
            amount=Decimal('100.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            created_by=self.user,
        )
        resp = self.client.get(reverse('members:member_detail', kwargs={'pk': self.member.pk}))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Staff')
        self.assertContains(resp, 'Pay Staff')

    def test_excel_payments_db_includes_created_by(self):
        PaymentHistory.objects.create(
            member=self.member,
            payment_date=date.today(),
            amount=Decimal('100.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            invoice_number='SHGF/CB/1',
            created_by=self.user,
        )
        buf = generate_excel_file(all_payments=True)
        wb = load_workbook(buf)
        headers = [c.value for c in wb['Payments DB'][1]]
        self.assertIn('created_by_id', headers)
        self.assertIn('created_by_username', headers)
        uid_idx = headers.index('created_by_id')
        uname_idx = headers.index('created_by_username')
        inv_idx = headers.index('invoice_number')
        row = next(
            r
            for r in wb['Payments DB'].iter_rows(min_row=2)
            if r[inv_idx].value == 'SHGF/CB/1'
        )
        self.assertEqual(row[uid_idx].value, self.user.pk)
        self.assertEqual(row[uname_idx].value, 'pay_staff')

        hist = [c.value for c in wb['Payment History'][1]]
        self.assertIn('Created By', hist)
        created_idx = hist.index('Created By')
        inv_hist_idx = hist.index('Invoice Number')
        hist_row = next(
            r
            for r in wb['Payment History'].iter_rows(min_row=2)
            if r[inv_hist_idx].value == 'SHGF/CB/1'
        )
        self.assertEqual(hist_row[created_idx].value, 'Pay Staff')
