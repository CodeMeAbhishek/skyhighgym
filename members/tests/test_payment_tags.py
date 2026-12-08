"""Membership Invoice CTA should open the latest period payment after upgrades."""

from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase

from members.models import Member, MemberMembership, PaymentHistory
from members.templatetags.payment_tags import (
    get_payment_for_membership,
    latest_sale_payment_for_period,
)


class GetPaymentForMembershipTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            name='Invoice CTA Test',
            phone='+919911223344',
            reg_no='INV-CTA-1',
        )
        start = date(2026, 12, 5)
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Quarterly',
            start_date=start,
            end_date=start + timedelta(days=90),
            status='Active',
        )
        self.sale = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            amount=Decimal('4000.00'),
            payment_date=date(2026, 12, 4),
            payment_method='CASH',
            payment_type='GYM',
            invoice_number='SHGF/TEST/SALE',
        )
        self.upgrade = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            amount=Decimal('3250.00'),
            payment_date=date(2026, 12, 7),
            payment_method='CASH',
            payment_type='UPGRADE',
            invoice_number='SHGF/TEST/UPG',
        )

    def test_prefers_latest_upgrade_over_original_sale(self):
        payments = [self.sale, self.upgrade]
        chosen = get_payment_for_membership(payments, self.membership)
        self.assertEqual(chosen.pk, self.upgrade.pk)

    def test_prefers_latest_even_if_list_is_newest_first(self):
        payments = [self.upgrade, self.sale]
        chosen = get_payment_for_membership(payments, self.membership)
        self.assertEqual(chosen.pk, self.upgrade.pk)

    def test_skips_balance_receipt_even_when_newer(self):
        balance = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            amount=Decimal('500.00'),
            payment_date=date(2026, 12, 8),
            payment_method='CASH',
            payment_type='GYM',
            invoice_number='SHGF/TEST/BAL',
            clears_payment=self.upgrade,
        )
        payments = [self.sale, self.upgrade, balance]
        chosen = get_payment_for_membership(payments, self.membership)
        self.assertEqual(chosen.pk, self.upgrade.pk)

    def test_skips_refund_and_freeze_fee(self):
        refund = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            amount=Decimal('100.00'),
            payment_date=date(2026, 12, 9),
            payment_method='CASH',
            payment_type='GYM',
            refers_to=self.upgrade,
        )
        freeze = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            amount=Decimal('200.00'),
            payment_date=date(2026, 12, 10),
            payment_method='CASH',
            payment_type='FREEZE',
            invoice_number='SHGF/TEST/FRZ',
        )
        payments = list(self.member.payments.all())
        chosen = get_payment_for_membership(payments, self.membership)
        self.assertEqual(chosen.pk, self.upgrade.pk)
        self.assertNotEqual(chosen.pk, refund.pk)
        self.assertNotEqual(chosen.pk, freeze.pk)

    def test_queryset_helper_matches_filter(self):
        chosen = latest_sale_payment_for_period(self.membership)
        self.assertEqual(chosen.pk, self.upgrade.pk)
