"""Regression tests for payment cross-audit CRITICAL/MEDIUM fixes (#1–#9)."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from members.models import (
    Member,
    MemberMembership,
    MembershipPackage,
    PaymentHistory,
    PaymentInvoiceLine,
)
from members.templatetags.payment_tags import latest_sale_payment_for_period
from members.utils.report_queries import due_membership_row, pt_sales_row


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class PaymentEditNoMergeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('audit_merge', 'am@example.com', 'x')
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            name='Merge Guard', phone='+919900000101', reg_no='AUD-M1'
        )
        today = date.today()
        self.sale = PaymentHistory.objects.create(
            member=self.member,
            payment_date=today,
            amount=Decimal('3000.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/AUD/SALE',
            notes='original sale',
        )
        self.upgrade = PaymentHistory.objects.create(
            member=self.member,
            payment_date=today,
            amount=Decimal('4000.00'),
            rem_amount=Decimal('0'),
            payment_type='UPGRADE',
            payment_method='CASH',
            invoice_number='SHGF/AUD/UPG',
            notes='upgrade same day',
        )

    def test_edit_does_not_merge_same_date_sibling(self):
        url = reverse(
            'members:edit_payment',
            kwargs={'pk': self.member.pk, 'payment_pk': self.upgrade.pk},
        )
        resp = self.client.post(url, {
            'payment_date': self.upgrade.payment_date.isoformat(),
            'amount': '4500.00',
            'rem_amount': '0',
            'payment_type': 'UPGRADE',
            'payment_method': 'CASH',
            'transaction_id': '',
            'notes': 'edited upgrade kept',
        })
        self.assertIn(resp.status_code, (200, 302))
        self.assertTrue(PaymentHistory.objects.filter(pk=self.sale.pk).exists())
        self.assertTrue(PaymentHistory.objects.filter(pk=self.upgrade.pk).exists())
        self.upgrade.refresh_from_db()
        self.sale.refresh_from_db()
        self.assertEqual(self.upgrade.amount, Decimal('4500.00'))
        self.assertEqual(self.upgrade.notes, 'edited upgrade kept')
        self.assertEqual(self.sale.invoice_number, 'SHGF/AUD/SALE')
        self.assertEqual(self.sale.notes, 'original sale')


@override_settings(SECURE_SSL_REDIRECT=False)
class AddPaymentInvoiceLinesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('audit_add', 'aa@example.com', 'x')
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            name='Add Lines', phone='+919900000102', reg_no='AUD-A1'
        )
        self.pkg = MembershipPackage.objects.create(
            name='AUD 1M',
            program_type='GP',
            duration_value=1,
            duration_unit='MONTHS',
            rack_rate=Decimal('5000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
            category=MembershipPackage.CATEGORY_GENERAL,
        )
        start = date.today()
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=start,
            end_date=start + timedelta(days=30),
            status='Active',
        )

    def test_add_payment_with_period_stamps_invoice_line(self):
        url = reverse('members:add_payment', kwargs={'pk': self.member.pk})
        resp = self.client.post(url, {
            'payment_date': date.today().isoformat(),
            'amount': '4500.00',
            'rem_amount': '0',
            'payment_type': 'GYM',
            'payment_method': 'CASH',
            'transaction_id': '',
            'notes': 'adhoc with period',
            'period': self.membership.pk,
        })
        self.assertEqual(resp.status_code, 302)
        pay = PaymentHistory.objects.get(member=self.member, period=self.membership)
        line = PaymentInvoiceLine.objects.get(payment=pay)
        self.assertEqual(line.period_id, self.membership.pk)
        self.assertEqual(line.amount, Decimal('5000.00'))  # rack, not cash paid


@override_settings(SECURE_SSL_REDIRECT=False)
class RefundRemAdjustTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('audit_ref', 'ar@example.com', 'x')
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            name='Refund Rem', phone='+919900000103', reg_no='AUD-R1'
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            payment_date=date.today(),
            amount=Decimal('5000.00'),
            rem_amount=Decimal('2000.00'),
            payment_type='GYM',
            payment_method='CASH',
        )

    def test_refund_reduces_original_rem(self):
        url = reverse(
            'members:add_refund',
            kwargs={'pk': self.member.pk, 'payment_pk': self.payment.pk},
        )
        resp = self.client.post(url, {
            'amount': '1500.00',
            'notes': 'partial refund clears some dues',
        })
        self.assertIn(resp.status_code, (200, 302))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.rem_amount, Decimal('500.00'))
        self.assertTrue(
            PaymentHistory.objects.filter(refers_to=self.payment, amount=Decimal('1500.00')).exists()
        )


class DueAndPtReportFilterTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            name='Report Filters', phone='+919900000104', reg_no='AUD-RF1'
        )
        self.pkg = MembershipPackage.objects.create(
            name='PT AUD',
            program_type='PP',
            duration_value=1,
            duration_unit='MONTHS',
            rack_rate=Decimal('8000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
            category=MembershipPackage.CATEGORY_GENERAL,
            session_limit=12,
        )
        start = date.today()
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            membership_type='Personal Programme',
            program_type='PP',
            plan='PP Monthly',
            start_date=start,
            end_date=start + timedelta(days=30),
            status='Active',
        )
        self.sale = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=start,
            amount=Decimal('5000.00'),
            rem_amount=Decimal('1000.00'),
            payment_type='PP',
            payment_method='CASH',
            invoice_number='SHGF/AUD/PP1',
        )
        self.upgrade = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=start,
            amount=Decimal('3000.00'),
            rem_amount=Decimal('0'),
            payment_type='UPGRADE',
            payment_method='CASH',
            invoice_number='SHGF/AUD/PP2',
        )
        self.transfer_fee = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=start,
            amount=Decimal('100.00'),
            rem_amount=Decimal('0'),
            payment_type='TRANSFER',
            payment_method='CASH',
            invoice_number='SHGF/AUD/XFER',
        )
        self.balance = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=start,
            amount=Decimal('500.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            clears_payment=self.sale,
            invoice_number='SHGF/AUD/BAL',
        )

    def test_due_row_primary_is_latest_sale_not_transfer_or_balance(self):
        row = due_membership_row(self.membership)
        self.assertEqual(row['price'], Decimal('3000.00'))
        primary = latest_sale_payment_for_period(self.membership)
        self.assertEqual(primary.pk, self.upgrade.pk)

    def test_pt_sales_prefers_latest_invoice_number(self):
        row = pt_sales_row(self.membership)
        self.assertEqual(row['invoice'], 'SHGF/AUD/PP2')
        # PP + UPGRADE amounts; transfer/balance excluded from sum path for PT types
        self.assertEqual(row['amount'], Decimal('8000.00'))


@override_settings(SECURE_SSL_REDIRECT=False)
class TransferSyncsInvoiceLinePeriodTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('audit_xfer', 'ax@example.com', 'x')
        self.client.force_login(self.user)
        self.source = Member.objects.create(
            name='Source Xfer', phone='+919900000105', reg_no='AUD-X1'
        )
        self.target = Member.objects.create(
            name='Target Xfer', phone='+919900000106', reg_no='AUD-X2'
        )
        self.pkg = MembershipPackage.objects.create(
            name='Xfer 1M',
            program_type='GP',
            duration_value=1,
            duration_unit='MONTHS',
            rack_rate=Decimal('3000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
            category=MembershipPackage.CATEGORY_GENERAL,
        )
        start = date.today()
        end = start + timedelta(days=30)
        self.membership = MemberMembership.objects.create(
            member=self.source,
            package=self.pkg,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=start,
            end_date=end,
            status='Active',
        )
        self.payment = PaymentHistory.objects.create(
            member=self.source,
            period=self.membership,
            payment_date=start,
            amount=Decimal('3000.00'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
        )
        PaymentInvoiceLine.objects.create(
            payment=self.payment,
            period=self.membership,
            package=self.pkg,
            line_no=1,
            plan_name='Xfer 1M',
            program_type='GP',
            program_label='General Programme (GP)',
            duration_label='1 Month',
            start_date=start,
            end_date=end,
            amount=Decimal('3000.00'),
        )

    def test_transfer_updates_line_period(self):
        url = reverse(
            'members:transfer_membership',
            args=[self.source.pk, self.membership.pk],
        )
        start = self.membership.start_date
        end = self.membership.end_date
        resp = self.client.post(url, {
            'target_member': self.target.pk,
            'start_date': start.strftime('%d-%m-%Y'),
            'end_date': end.strftime('%d-%m-%Y'),
            'fee_amount': '0',
            'payment_method': 'CASH',
            'notes': '',
        })
        self.assertIn(resp.status_code, (200, 302))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.member_id, self.target.pk)
        line = PaymentInvoiceLine.objects.get(payment=self.payment)
        self.assertEqual(line.period_id, self.payment.period_id)
        self.assertNotEqual(line.period_id, self.membership.pk)
