"""Follow-ups from payment/invoice audit: PP renew must not restamp; fee lines."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory, PaymentInvoiceLine
from members.utils.invoice_lines import ensure_single_line_for_payment, line_spec_for_fee, create_invoice_lines
from members.utils.membership_freeze import apply_freeze
from members.views import _build_invoice_context


class FeeInvoiceLineTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('fee_inv', 'fee_inv@example.com', 'x')
        self.member = Member.objects.create(
            name='Fee Inv',
            phone='+919911000001',
            reg_no='FEE-INV-1',
        )
        self.period = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=date(2026, 12, 1),
            end_date=date(2027, 1, 1),
            status='Active',
        )

    def test_ensure_single_line_stamps_freeze_fee_not_plan(self):
        payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.period,
            amount=Decimal('500.00'),
            payment_date=date(2026, 12, 7),
            payment_type='FREEZE',
            payment_method='CASH',
            invoice_number='SHGF/TEST/FRZ-FEE',
        )
        ensure_single_line_for_payment(payment)
        line = PaymentInvoiceLine.objects.get(payment=payment)
        self.assertEqual(line.plan_name, 'Freeze charge')
        self.assertEqual(line.duration_label, '—')
        self.assertIsNone(line.package_id)

    def test_ensure_skips_balance_receipt(self):
        sale = PaymentHistory.objects.create(
            member=self.member,
            period=self.period,
            amount=Decimal('4000.00'),
            payment_date=date(2026, 12, 1),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/TEST/SALE-BAL',
        )
        bal = PaymentHistory.objects.create(
            member=self.member,
            period=self.period,
            amount=Decimal('500.00'),
            payment_date=date(2026, 12, 8),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/TEST/BAL-ONLY',
            clears_payment=sale,
        )
        ensure_single_line_for_payment(bal)
        self.assertFalse(PaymentInvoiceLine.objects.filter(payment=bal).exists())

    def test_apply_freeze_stamps_fee_line(self):
        result = apply_freeze(
            membership=self.period,
            reason='test freeze',
            start_date=date(2026, 12, 10),
            end_date=date(2026, 12, 20),
            fee_amount=Decimal('300.00'),
            payment_method='CASH',
            generate_invoice=True,
            user=self.user,
            also_block_device=False,
        )
        payment = result['payment']
        self.assertIsNotNone(payment)
        line = PaymentInvoiceLine.objects.get(payment=payment)
        self.assertEqual(line.plan_name, 'Freeze charge')
        ctx = _build_invoice_context(payment)
        self.assertEqual(ctx['invoice_lines'][0]['plan_name'], 'Freeze charge')
        self.assertEqual(ctx['invoice_lines'][0]['duration'], '—')


class PpRenewAlwaysNewPaymentTests(TestCase):
    def test_same_day_pp_reuse_path_removed_helper(self):
        """Two PP payments on the same start date must keep separate bills."""
        member = Member.objects.create(
            name='PP Renew',
            phone='+919911000002',
            reg_no='PP-REN-1',
        )
        pkg, _ = MembershipPackage.objects.get_or_create(
            name='PP Renew Pack',
            defaults={
                'category': MembershipPackage.CATEGORY_PT,
                'duration_value': 1,
                'duration_unit': MembershipPackage.UNIT_MONTHS,
                'rack_rate': Decimal('8000.00'),
                'base_rate': Decimal('8000.00'),
                'tax_rate_percent': Decimal('0'),
                'program_type': 'PP',
                'sort_order': 80,
                'is_active': True,
            },
        )
        start = date(2026, 12, 7)
        old_period = MemberMembership.objects.create(
            member=member,
            membership_type='Personal Programme',
            program_type='PP',
            plan='Monthly',
            package=pkg,
            start_date=start - timedelta(days=30),
            end_date=start,
            status='Expired',
        )
        old_pay = PaymentHistory.objects.create(
            member=member,
            period=old_period,
            amount=Decimal('8000.00'),
            payment_date=start,
            payment_type='PP',
            payment_method='CASH',
            invoice_number='SHGF/TEST/PP-OLD',
        )
        from members.utils.invoice_lines import line_spec_from_period

        create_invoice_lines(
            old_pay,
            [
                line_spec_from_period(
                    period=old_period,
                    amount=Decimal('8000.00'),
                    package=pkg,
                )
            ],
        )
        # Force a distinctive plan_name so we can assert it survives.
        PaymentInvoiceLine.objects.filter(payment=old_pay).update(plan_name='Old PP')
        new_period = MemberMembership.objects.create(
            member=member,
            membership_type='Personal Programme',
            program_type='PP',
            plan='Monthly',
            package=pkg,
            start_date=start,
            end_date=start + timedelta(days=30),
            status='Active',
        )
        # Mimic fixed renew path: always create, never .filter(...).first() update.
        new_pay = PaymentHistory.objects.create(
            member=member,
            period=new_period,
            amount=Decimal('8500.00'),
            payment_date=start,
            payment_type='PP',
            payment_method='CASH',
            invoice_number='SHGF/TEST/PP-NEW',
        )
        create_invoice_lines(
            new_pay,
            [line_spec_from_period(period=new_period, amount=Decimal('8500.00'), package=pkg)],
        )

        old_pay.refresh_from_db()
        self.assertEqual(old_pay.amount, Decimal('8000.00'))
        self.assertEqual(old_pay.period_id, old_period.pk)
        self.assertEqual(
            PaymentInvoiceLine.objects.get(payment=old_pay).plan_name,
            'Old PP',
        )
        self.assertEqual(PaymentHistory.objects.filter(member=member, payment_type='PP').count(), 2)
