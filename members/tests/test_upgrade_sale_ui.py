"""Upgrade page uses the same sale-sheet structure / payment fields as renew."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from members.forms import UpgradeMembershipForm
from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory
from members.sale_ui import upgrade_sale_copy


class UpgradeSaleSheetTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_superuser('upg_sale', 'upg_sale@example.com', 'x')
        self.member = Member.objects.create(
            name='Upgrade Sale UI',
            phone='+919911778899',
            reg_no='UPG-UI-1',
        )
        self.pkg_1m = MembershipPackage.objects.create(
            name='UPG UI 1M',
            program_type='GP',
            duration_value=1,
            duration_unit='MONTHS',
            rack_rate=Decimal('3000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
            category=MembershipPackage.CATEGORY_GENERAL,
        )
        self.pkg_3m = MembershipPackage.objects.create(
            name='UPG UI 3M',
            program_type='GP',
            duration_value=3,
            duration_unit='MONTHS',
            rack_rate=Decimal('7000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
            category=MembershipPackage.CATEGORY_GENERAL,
            upgrade_grace_days=2,
        )
        start = date.today()
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.pkg_1m,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=start,
            end_date=start + timedelta(days=30),
            status='Active',
        )
        PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            amount=Decimal('3000.00'),
            rem_amount=Decimal('0'),
            payment_date=start,
            payment_method='CASH',
            payment_type='GYM',
        )

    def test_sale_copy_labels(self):
        copy = upgrade_sale_copy()
        self.assertEqual(copy['heading'], 'Upgrade Plan')
        self.assertIn('Upgrade', copy['submit_label'])

    def test_form_includes_sale_payment_extras(self):
        form = UpgradeMembershipForm(
            membership=self.membership,
            credit=Decimal('3000.00'),
            member=self.member,
            user=self.user,
        )
        for name in ('bank_name', 'cheque_number', 'upi_or_ref', 'invoice_date', 'payment_date', 'rem_amount_due_date', 'transaction_id'):
            self.assertIn(name, form.fields)
        self.assertNotIn(self.pkg_1m, form.fields['package'].queryset)
        self.assertIn(self.pkg_3m, form.fields['package'].queryset)

    def test_get_renders_sale_shell(self):
        self.client.force_login(self.user)
        url = reverse('members:upgrade_membership', args=[self.member.pk, self.membership.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'regReissueSection')
        self.assertContains(resp, 'id_reissue_reg_no')
        self.assertTrue(resp.context.get('can_change_member_reg_no'))
        self.assertContains(resp, 'shg-sale')
        self.assertContains(resp, 'shg-sale-plan-table')
        self.assertContains(resp, 'salePayModes')
        self.assertContains(resp, 'saleCalculator')
        self.assertContains(resp, 'Upgrade credit')
        self.assertContains(resp, 'UPG UI 3M')
        self.assertNotContains(resp, 'id="upgradeForm"')

    def test_post_records_payment_extras(self):
        self.client.force_login(self.user)
        url = reverse('members:upgrade_membership', args=[self.member.pk, self.membership.pk])
        resp = self.client.post(url, {
            'package': self.pkg_3m.pk,
            'discount_amount': '0',
            'surcharge_amount': '0',
            'grace_days': '0',
            'amount_paid': '4000.00',
            'rem_amount': '0',
            'payment_method': 'UPI',
            'transaction_id': 'TXN-UPG-1',
            'upi_or_ref': 'nayan@upi',
            'payment_date': date.today().isoformat(),
            'invoice_date': date.today().isoformat(),
            'generate_invoice': 'on',
            'notes': 'Upgrade sale sheet',
        }, follow=False)
        self.assertIn(resp.status_code, (302, 303))
        pay = PaymentHistory.objects.filter(
            member=self.member, payment_type='UPGRADE'
        ).order_by('-pk').first()
        self.assertIsNotNone(pay)
        self.assertEqual(pay.payment_method, 'UPI')
        self.assertEqual(pay.transaction_id, 'TXN-UPG-1')
        self.assertEqual(pay.upi_or_ref, 'nayan@upi')
        self.assertEqual(pay.amount, Decimal('4000.00'))
        from members.models import PaymentInvoiceLine
        line = PaymentInvoiceLine.objects.get(payment=pay)
        # Line stores package rack; cash paid stays on PaymentHistory.amount
        self.assertEqual(line.amount, Decimal('7000.00'))
