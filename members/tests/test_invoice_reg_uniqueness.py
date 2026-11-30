"""Invoice + registration numbers must never duplicate across sale / create paths."""

from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from members.models import InvoiceSeries, Member, PaymentHistory, RegNoSeries
from members.utils.invoice_series import allocate_invoice_number, indian_fy_label
from members.utils.member_create import allocate_reg_no, next_invoice_number
from members.utils.reg_no_series import format_reg_no


class InvoiceNumberUniquenessTests(TestCase):
    def test_sequential_allocations_are_unique(self):
        issued = [next_invoice_number() for _ in range(12)]
        self.assertEqual(len(issued), len(set(issued)))
        fy = indian_fy_label()
        for inv in issued:
            self.assertRegex(inv, rf'^SHGF/{fy}/\d+$')

    def test_skips_already_issued_bill_numbers(self):
        fy = indian_fy_label()
        series, _ = InvoiceSeries.objects.get_or_create(
            key=f'fy:{fy}',
            defaults={'prefix': 'SHGF', 'next_number': 1},
        )
        series.next_number = 1
        series.prefix = 'SHGF'
        series.save(update_fields=['next_number', 'prefix', 'updated_at'])

        member = Member.objects.create(reg_no='ZINV1', name='Inv Skip', phone='+919100000001')
        # Hole at N=1 and N=2 already on a payment while counter still at 1
        PaymentHistory.objects.create(
            member=member,
            payment_date=date.today(),
            amount=Decimal('100'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number=f'SHGF/{fy}/1',
        )
        PaymentHistory.objects.create(
            member=member,
            payment_date=date.today(),
            amount=Decimal('100'),
            rem_amount=Decimal('0'),
            payment_type='PP',
            payment_method='CASH',
            invoice_number=f'SHGF/{fy}/2',
        )

        first = allocate_invoice_number()
        second = allocate_invoice_number()
        self.assertEqual(first, f'SHGF/{fy}/3')
        self.assertEqual(second, f'SHGF/{fy}/4')
        self.assertNotEqual(first, second)

    def test_db_rejects_duplicate_invoice_number(self):
        member = Member.objects.create(reg_no='ZINV2', name='Inv Dup', phone='+919100000002')
        inv = next_invoice_number()
        PaymentHistory.objects.create(
            member=member,
            payment_date=date.today(),
            amount=Decimal('50'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number=inv,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                PaymentHistory.objects.create(
                    member=member,
                    payment_date=date.today(),
                    amount=Decimal('50'),
                    rem_amount=Decimal('0'),
                    payment_type='PP',
                    payment_method='CASH',
                    invoice_number=inv,
                )

    def test_deleted_payment_does_not_reuse_bill_no(self):
        member = Member.objects.create(reg_no='ZINV3', name='Inv Del', phone='+919100000003')
        first = next_invoice_number()
        pay = PaymentHistory.objects.create(
            member=member,
            payment_date=date.today(),
            amount=Decimal('10'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number=first,
        )
        pay.delete()
        again = next_invoice_number()
        self.assertNotEqual(again, first)


class RegNoUniquenessTests(TestCase):
    def test_letter_series_unique_and_monotonic(self):
        a1 = allocate_reg_no('A')
        a2 = allocate_reg_no('A')
        a3 = allocate_reg_no('A')
        self.assertEqual(len({a1, a2, a3}), 3)
        self.assertTrue(all(r.startswith('A') for r in (a1, a2, a3)))
        self.assertEqual(int(a2[1:]), int(a1[1:]) + 1)
        self.assertEqual(int(a3[1:]), int(a2[1:]) + 1)

    def test_num_and_uq_series_isolated(self):
        n1 = allocate_reg_no('NUM')
        u1 = allocate_reg_no('UQ')
        n2 = allocate_reg_no('NUM')
        u2 = allocate_reg_no('UQ')
        self.assertEqual(len({n1, n2, u1, u2}), 4)
        self.assertTrue(n1.isdigit() and n2.isdigit())
        self.assertTrue(u1.startswith('UQ-') and u2.startswith('UQ-'))

    def test_skips_existing_reg_no_holes(self):
        Member.objects.create(reg_no='B1', name='Hole1', phone='+919100000011')
        Member.objects.create(reg_no='B2', name='Hole2', phone='+919100000012')
        RegNoSeries.objects.update_or_create(key='B', defaults={'next_number': 1})
        nxt = allocate_reg_no('B')
        self.assertEqual(nxt, 'B3')

    def test_db_rejects_duplicate_reg_no(self):
        Member.objects.create(reg_no='C99', name='Dup1', phone='+919100000021')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Member.objects.create(reg_no='C99', name='Dup2', phone='+919100000022')

    def test_allocate_never_returns_existing(self):
        # Pre-seed counter behind real members
        Member.objects.create(reg_no=format_reg_no('D', 5), name='D5', phone='+919100000031')
        Member.objects.create(reg_no=format_reg_no('D', 6), name='D6', phone='+919100000032')
        RegNoSeries.objects.update_or_create(key='D', defaults={'next_number': 5})
        got = {allocate_reg_no('D') for _ in range(3)}
        self.assertTrue(got.isdisjoint({'D5', 'D6'}))
        self.assertEqual(len(got), 3)
