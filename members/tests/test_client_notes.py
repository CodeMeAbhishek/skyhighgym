"""Client-friendly payment comments and membership remarks."""

from datetime import date
from decimal import Decimal

from django.test import TestCase

from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory
from members.utils.client_notes import (
    balance_payment_comment,
    humanize_payment_notes,
    upgrade_membership_remark,
    upgrade_payment_comment,
)
from members.views import _build_invoice_context


class ClientNotesHelpersTests(TestCase):
    def test_upgrade_comment_mentions_credit_plainly(self):
        text = upgrade_payment_comment(
            from_label='GYM WORKOUT',
            credit=Decimal('3000.00'),
        )
        self.assertIn('Membership upgraded to GYM WORKOUT', text)
        self.assertIn('Credit of ₹3,000', text)
        self.assertNotIn('surcharge', text.lower())
        self.assertNotIn('due ₹', text.lower())

    def test_upgrade_remark_is_short(self):
        self.assertEqual(
            upgrade_membership_remark(from_label='GYM WORKOUT'),
            'Upgraded to GYM WORKOUT',
        )

    def test_humanize_legacy_upgrade_invoice_notes(self):
        raw = (
            'Upgraded from GYM WORKOUT → GYM WORKOUT; credit ₹3000.00; '
            'discount ₹0; surcharge ₹0; due ₹4000.00; extra days 0.'
        )
        text = humanize_payment_notes(raw)
        self.assertIn('Membership upgraded to GYM WORKOUT', text)
        self.assertIn('Credit of ₹3,000', text)
        self.assertNotIn('due ₹4000', text)

    def test_balance_comment_plain(self):
        text = balance_payment_comment(
            amount=Decimal('500'),
            invoice='SHGF/2026-27/328',
            sale_date=date(2026, 12, 5),
        )
        self.assertEqual(
            text,
            'Balance payment of ₹500 for invoice SHGF/2026-27/328 (original sale 05-12-2026)',
        )

    def test_invoice_context_humanizes_legacy_upgrade_comment(self):
        member = Member.objects.create(
            name='Comment Test',
            phone='+919911665544',
            reg_no='CMT-1',
        )
        pkg = MembershipPackage.objects.create(
            name='GYM WORKOUT',
            program_type='GP',
            duration_value=3,
            duration_unit='MONTHS',
            rack_rate=Decimal('7000.00'),
            base_rate=Decimal('1.00'),
            is_active=True,
        )
        period = MemberMembership.objects.create(
            member=member,
            package=pkg,
            membership_type='Gym',
            program_type='GP',
            plan='Quarterly',
            start_date=date(2026, 12, 7),
            end_date=date(2027, 3, 7),
            status='Active',
        )
        payment = PaymentHistory.objects.create(
            member=member,
            period=period,
            amount=Decimal('4000.00'),
            payment_date=date(2026, 12, 7),
            payment_type='UPGRADE',
            payment_method='OTHER',
            invoice_number='SHGF/TEST/CMT-UPG',
            notes=(
                'Upgraded from GYM WORKOUT → GYM WORKOUT; credit ₹3000.00; '
                'discount ₹0; surcharge ₹0; due ₹4000.00; extra days 0.'
            ),
        )
        ctx = _build_invoice_context(payment)
        self.assertIn('Membership upgraded to GYM WORKOUT', ctx['comments'])
        self.assertIn('Credit of ₹3,000', ctx['comments'])
        self.assertNotIn('due ₹4000', ctx['comments'])
