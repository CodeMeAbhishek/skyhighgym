"""Backup Excel must include package / discount / invoice structural sheets."""

from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from openpyxl import load_workbook

from members.excel_utils import generate_excel_file
from members.models import (
    Coupon,
    Member,
    MemberMembership,
    MembershipPackage,
    PaymentHistory,
    PaymentInvoiceLine,
)


User = get_user_model()


class ExcelBackupCompletenessTests(TestCase):
    def setUp(self):
        self.pkg = MembershipPackage.objects.create(
            name='Annual GT',
            category=MembershipPackage.CATEGORY_GENERAL,
            duration_value=12,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            session_limit=None,
            rack_rate=Decimal('18000.00'),
            base_rate=Decimal('18000.00'),
            program_type='GP',
            sort_order=10,
        )
        self.coupon = Coupon.objects.create(
            code='SAVE100',
            discount_type=Coupon.DISCOUNT_FLAT,
            value=Decimal('100.00'),
            max_redemptions=10,
            valid_until=date.today() + timedelta(days=30),
            status=Coupon.STATUS_ACTIVE,
        )
        self.member = Member.objects.create(
            reg_no='X1',
            name='Export Member',
            phone='+919911122233',
            first_name='Export',
            last_name='Member',
            client_id='9911122233',
            address='Test Street',
        )
        self.period = MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            membership_type='Gym',
            program_type='GP',
            plan='Annual',
            start_date=date.today(),
            end_date=date.today() + timedelta(days=365),
            add_on_days=0,
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.period,
            payment_date=date.today(),
            amount=Decimal('1.00'),
            rem_amount=Decimal('0.00'),
            payment_type='GYM',
            payment_method='UPI',
            invoice_number='SHGF/TEST/1',
            cgst_amount=Decimal('0.08'),
            sgst_amount=Decimal('0.08'),
            discount_amount=Decimal('17999.00'),
            coupon=self.coupon,
            coupon_code='SAVE100',
        )
        PaymentInvoiceLine.objects.create(
            payment=self.payment,
            period=self.period,
            package=self.pkg,
            line_no=1,
            plan_name=self.pkg.name,
            program_type='GP',
            program_label='General Programme',
            duration_label='12 months',
            amount=Decimal('1.00'),
        )

    def test_full_backup_includes_structural_sheets_and_fields(self):
        buf = generate_excel_file(
            all_members=True,
            all_renewals=True,
            all_pps=True,
            all_payments=True,
            include_payment_info_in_sheets=True,
            all_plans=True,
            all_attendance=True,
        )
        wb = load_workbook(BytesIO(buf.getvalue()), data_only=True)

        for sheet in (
            'Members DB',
            'Packages DB',
            'Coupons DB',
            'Employees DB',
            'Memberships DB',
            'Payments DB',
            'Invoice Lines DB',
            'Payment History',
        ):
            self.assertIn(sheet, wb.sheetnames, sheet)

        members_headers = [c.value for c in wb['Members DB'][1]]
        self.assertIn('client_id', members_headers)
        self.assertIn('address', members_headers)
        self.assertIn('gstin', members_headers)

        pkg_headers = [c.value for c in wb['Packages DB'][1]]
        self.assertEqual(pkg_headers[0], 'id')
        self.assertIn('session_limit', pkg_headers)
        self.assertIn('rack_rate', pkg_headers)
        self.assertIn('base_rate', pkg_headers)
        pkg_names = [row[1].value for row in wb['Packages DB'].iter_rows(min_row=2) if row[1].value]
        self.assertIn('Annual GT', pkg_names)

        mm_headers = [c.value for c in wb['Memberships DB'][1]]
        self.assertIn('package_id', mm_headers)
        self.assertIn('package_name', mm_headers)
        self.assertIn('add_on_days', mm_headers)
        self.assertIn('status', mm_headers)
        pkg_id_idx = mm_headers.index('package_id')
        mm_pkg_ids = [
            row[pkg_id_idx].value
            for row in wb['Memberships DB'].iter_rows(min_row=2)
            if row[pkg_id_idx].value
        ]
        self.assertIn(self.pkg.pk, mm_pkg_ids)

        pay_headers = [c.value for c in wb['Payments DB'][1]]
        for col in (
            'discount_amount',
            'surcharge_amount',
            'cgst_amount',
            'sgst_amount',
            'invoice_number',
            'coupon_code',
            'bank_name',
            'upi_or_ref',
            'created_by_id',
            'created_by_username',
        ):
            self.assertIn(col, pay_headers)
        discount_idx = pay_headers.index('discount_amount')
        invoice_idx = pay_headers.index('invoice_number')
        pay_discounts = {
            row[invoice_idx].value: row[discount_idx].value
            for row in wb['Payments DB'].iter_rows(min_row=2)
            if row[invoice_idx].value
        }
        self.assertEqual(float(pay_discounts['SHGF/TEST/1']), 17999.0)

        hist_headers = [c.value for c in wb['Payment History'][1]]
        self.assertIn('Discount Amount', hist_headers)
        self.assertIn('Package', hist_headers)
        self.assertIn('Invoice Number', hist_headers)
        self.assertIn('Created By', hist_headers)

        line_headers = [c.value for c in wb['Invoice Lines DB'][1]]
        self.assertIn('package_id', line_headers)
        self.assertIn('plan_name', line_headers)
