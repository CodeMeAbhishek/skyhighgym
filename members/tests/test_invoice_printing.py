"""Invoice face: apply_taxes gating + Comments from sale notes."""

from datetime import date
from decimal import Decimal

from django.template.loader import render_to_string
from django.test import TestCase

from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory
from members.utils.member_create import create_member_from_cleaned_data
from members.views import _build_invoice_context


_seq = 0


def _minimal_member(gstin='24ABCDE1234F1Z5'):
    global _seq
    _seq += 1
    suffix = f'{_seq:04d}'
    return Member.objects.create(
        name='Invoice Test',
        phone=f'+9199111{suffix}',
        reg_no=f'INV-T-{suffix}',
        gstin=gstin,
    )


def _period(member, package):
    start = date.today()
    end = package.compute_end_date(start)
    return MemberMembership.objects.create(
        member=member,
        membership_type='Gym',
        plan='Monthly',
        program_type='GP',
        package=package,
        start_date=start,
        end_date=end,
        status=MemberMembership.STATUS_ACTIVE,
    )


class InvoicePrintingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.package, _ = MembershipPackage.objects.get_or_create(
            name='Invoice Print GP',
            defaults={
                'category': MembershipPackage.CATEGORY_GENERAL,
                'duration_value': 1,
                'duration_unit': MembershipPackage.UNIT_MONTHS,
                'rack_rate': Decimal('1180.00'),
                'base_rate': Decimal('1180.00'),
                'tax_rate_percent': Decimal('18.00'),
                'program_type': 'GP',
                'sort_order': 99,
                'is_active': True,
            },
        )

    def _payment(self, *, apply_taxes, cgst=None, sgst=None, notes=''):
        global _seq
        _seq += 1
        member = _minimal_member()
        period = _period(member, self.package)
        return PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=date.today(),
            amount=Decimal('1180.00'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number=f'SHGF/2026-27/9{_seq:02d}',
            apply_taxes=apply_taxes,
            cgst_amount=cgst,
            sgst_amount=sgst,
            notes=notes,
        )

    def test_show_taxes_follows_apply_taxes_not_only_stamped_amounts(self):
        with_taxes = self._payment(
            apply_taxes=True,
            cgst=Decimal('90.00'),
            sgst=Decimal('90.00'),
        )
        without_taxes = self._payment(apply_taxes=False, cgst=None, sgst=None)

        ctx_on = _build_invoice_context(with_taxes)
        ctx_off = _build_invoice_context(without_taxes)

        self.assertTrue(ctx_on['show_taxes'])
        self.assertEqual(ctx_on['document_title'], 'Tax Invoice')
        self.assertNotEqual(ctx_on.get('cgst_amount'), '')

        self.assertFalse(ctx_off['show_taxes'])
        self.assertEqual(ctx_off['document_title'], 'Invoice')
        self.assertEqual(ctx_off.get('cgst_amount'), '')
        self.assertEqual(ctx_off.get('sgst_amount'), '')

    def test_invoice_html_hides_gst_blocks_when_taxes_off(self):
        payment = self._payment(
            apply_taxes=False,
            notes='Cash without GST',
        )
        ctx = _build_invoice_context(payment)
        html = render_to_string('members/_invoice_document.html', ctx)

        self.assertNotIn('GST NO', html)
        self.assertNotIn(payment.member.gstin, html)
        self.assertIn('Cash without GST', html)
        self.assertIn('shg-inv__comments', html)

    def test_invoice_html_shows_tax_breakdown_when_taxes_on(self):
        payment = self._payment(
            apply_taxes=True,
            cgst=Decimal('90.00'),
            sgst=Decimal('90.00'),
            notes='AXIS QR',
        )
        ctx = _build_invoice_context(payment)
        html = render_to_string('members/_invoice_document.html', ctx)

        self.assertIn('GST No', html)
        self.assertIn('₹90.00', html)
        self.assertIn('Amount Paid', html)
        self.assertIn('Payable Amount', html)
        self.assertIn('BILL FROM', html)
        self.assertIn('BILL TO', html)
        self.assertIn('Plan Amount', html)
        self.assertIn('AXIS QR', html)

    def test_invoice_html_shows_member_email(self):
        payment = self._payment(apply_taxes=False, notes='')
        payment.member.email = 'member.invoice@example.com'
        payment.member.save(update_fields=['email'])
        ctx = _build_invoice_context(payment)
        self.assertEqual(ctx['client_email'], 'member.invoice@example.com')
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('member.invoice@example.com', html)

    def test_invoice_omits_internal_received_by(self):
        from django.contrib.auth import get_user_model

        payment = self._payment(apply_taxes=False, notes='')
        staff = get_user_model().objects.create_user('inv_staff', password='x')
        payment.created_by = staff
        payment.save(update_fields=['created_by'])
        ctx = _build_invoice_context(payment)
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('Received by', html)
        self.assertNotIn('inv_staff', html)
        self.assertEqual(ctx.get('payment_log', [{}])[0].get('received_by'), 'Admin')

    def test_wizard_comments_persist_to_payment_notes(self):
        from django.contrib.auth import get_user_model
        from django.contrib.messages.middleware import MessageMiddleware
        from django.contrib.sessions.middleware import SessionMiddleware
        from django.test import RequestFactory

        User = get_user_model()
        user = User.objects.create_user(username='invcomment', password='pass')
        gp = self.package
        rf = RequestFactory()
        request = rf.post('/members/add/')
        request.user = user

        def _get_response(_req):
            return None

        SessionMiddleware(_get_response).process_request(request)
        request.session.save()
        MessageMiddleware(_get_response).process_request(request)

        start = date.today()
        cleaned = {
            'name': 'Comment Member',
            'phone': '+919922200002',
            'email': None,
            'gender': None,
            'dob': None,
            'aadhaar_number': None,
            'referred_by': None,
            'reg_no_series': 'A',
            'program_selection': 'GP',
            'package': gp,
            'package_id': gp.pk,
            'membership_plan': 'Monthly',
            'months_duration': None,
            'membership_start_date': start,
            'membership_end_date': None,
            'add_on_days': 0,
            'amount': Decimal('1180.00'),
            'rem_amount': Decimal('0'),
            'payment_method': 'CASH',
            'transaction_id': '',
            'add_pp': False,
            'apply_taxes': False,
            'comments': 'Paid by UPI — ref 8821',
        }
        member, _url = create_member_from_cleaned_data(
            request,
            cleaned,
            confirm_device_mapping=True,
        )
        payment = PaymentHistory.objects.filter(member=member).first()
        self.assertIsNotNone(payment)
        self.assertEqual(payment.notes, 'Paid by UPI — ref 8821')
        self.assertFalse(payment.apply_taxes)

        ctx = _build_invoice_context(payment)
        self.assertEqual(ctx['comments'], 'Paid by UPI — ref 8821')
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('Paid by UPI — ref 8821', html)