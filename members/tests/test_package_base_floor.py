"""Base rate is a hard sale floor; rack rate is the list / prefill price."""

from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from members.forms import MemberRegistrationPaymentForm, MemberRegistrationPlanForm
from members.models import MembershipPackage
from members.utils.package_pricing import (
    assert_above_floor,
    package_floor_price,
    package_list_price,
)


class PackagePricingHelpersTests(SimpleTestCase):
    class _Pkg:
        def __init__(self, rack, base):
            self.rack_rate = Decimal(str(rack))
            self.base_rate = Decimal(str(base))

    def test_list_uses_rack_floor_uses_base(self):
        pkg = self._Pkg('9000', '6000')
        self.assertEqual(package_list_price(pkg), Decimal('9000.00'))
        self.assertEqual(package_floor_price(pkg), Decimal('6000.00'))

    def test_assert_blocks_below_floor(self):
        msg = assert_above_floor(
            list_total=Decimal('9000'),
            discount=Decimal('4000'),
            floor=Decimal('6000'),
        )
        self.assertIsNotNone(msg)
        self.assertIn('6000', msg)

    def test_assert_allows_at_floor(self):
        self.assertIsNone(
            assert_above_floor(
                list_total=Decimal('9000'),
                discount=Decimal('3000'),
                floor=Decimal('6000'),
            )
        )


class RegistrationFloorFormTests(TestCase):
    def setUp(self):
        self.pkg = MembershipPackage.objects.create(
            name='PT Floor Test',
            category=MembershipPackage.CATEGORY_PT,
            program_type='PP',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            session_limit=12,
            rack_rate=Decimal('9000.00'),
            base_rate=Decimal('6000.00'),
            tax_rate_percent=Decimal('18.00'),
            is_active=True,
            sort_order=1,
        )

    def test_plan_suggests_rack_not_base(self):
        form = MemberRegistrationPlanForm(
            data={
                'program_selection': 'PP',
                'package': str(self.pkg.pk),
                'membership_start_date': '2026-12-04',
                'add_on_days': '0',
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['suggested_amount'], Decimal('9000.00'))

    def test_payment_rejects_discount_below_base(self):
        pay = MemberRegistrationPaymentForm(
            data={
                'amount': '5000.00',
                'rem_amount': '0',
                'payment_method': 'CASH',
                'discount_amount': '4000.00',
                'apply_taxes': False,
            },
            sale_list_total=Decimal('9000.00'),
            sale_base_floor=Decimal('6000.00'),
        )
        self.assertFalse(pay.is_valid())
        self.assertTrue(pay.errors.get('discount_amount') or pay.non_field_errors())

    def test_payment_allows_discount_to_base(self):
        pay = MemberRegistrationPaymentForm(
            data={
                'amount': '6000.00',
                'rem_amount': '0',
                'payment_method': 'CASH',
                'discount_amount': '3000.00',
                'apply_taxes': False,
            },
            sale_list_total=Decimal('9000.00'),
            sale_base_floor=Decimal('6000.00'),
        )
        self.assertTrue(pay.is_valid(), pay.errors)
