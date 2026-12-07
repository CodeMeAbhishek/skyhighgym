"""Upgrade due uses current package rack rate as credit (not prorated paid)."""

from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase

from members.membership_upgrade import upgrade_credit, upgrade_due
from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory


class UpgradeCreditFromPackageRackTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            name='Upgrade Credit Test',
            phone='+919900001111',
            reg_no='UPG-CR-1',
        )
        self.pkg_3m = MembershipPackage.objects.create(
            name='GYM WORKOUT',
            program_type='GP',
            duration_value=3,
            duration_unit='MONTHS',
            rack_rate=Decimal('7000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
        )
        self.pkg_6m = MembershipPackage.objects.create(
            name='GYM WORKOUT',
            program_type='GP',
            duration_value=6,
            duration_unit='MONTHS',
            rack_rate=Decimal('11000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
        )
        start = date(2026, 12, 5)
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.pkg_3m,
            membership_type='Gym',
            program_type='GP',
            plan='Quarterly',
            start_date=start,
            end_date=start + timedelta(days=90),
            status='Active',
        )
        # Paid more than rack — must not inflate credit above package rack.
        PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            amount=Decimal('10000.00'),
            rem_amount=Decimal('0'),
            payment_date=start,
            payment_method='UPI',
            payment_type='GYM',
        )

    def test_credit_is_current_package_rack_rate(self):
        self.assertEqual(upgrade_credit(self.membership), Decimal('7000.00'))

    def test_seven_k_to_eleven_k_asks_for_four_k(self):
        credit = upgrade_credit(self.membership)
        due = upgrade_due(self.pkg_6m.rack_rate, credit)
        self.assertEqual(due, Decimal('4000.00'))

    def test_same_or_cheaper_package_due_zero(self):
        credit = upgrade_credit(self.membership)
        self.assertEqual(upgrade_due(Decimal('7000.00'), credit), Decimal('0.00'))
        self.assertEqual(upgrade_due(Decimal('3000.00'), credit), Decimal('0.00'))
