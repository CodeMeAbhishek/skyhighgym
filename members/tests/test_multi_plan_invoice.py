"""Track 1: multi-plan sale → one Bill No + N PaymentInvoiceLine rows."""

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.messages.middleware import MessageMiddleware
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import RequestFactory, TestCase

from members.models import MemberMembership, MembershipPackage, PaymentHistory, PaymentInvoiceLine
from members.utils.member_create import create_member_from_cleaned_data
from members.views import _build_invoice_context


User = get_user_model()


def _seed():
    gp, _ = MembershipPackage.objects.get_or_create(
        name='E2E Monthly GP',
        defaults={
            'category': MembershipPackage.CATEGORY_GENERAL,
            'duration_value': 1,
            'duration_unit': MembershipPackage.UNIT_MONTHS,
            'rack_rate': Decimal('3000.00'),
            'base_rate': Decimal('3000.00'),
            'tax_rate_percent': Decimal('18.00'),
            'program_type': 'GP',
            'session_limit': 30,
            'sort_order': 10,
            'is_active': True,
        },
    )
    pp, _ = MembershipPackage.objects.get_or_create(
        name='E2E Monthly PP',
        defaults={
            'category': MembershipPackage.CATEGORY_PT,
            'duration_value': 1,
            'duration_unit': MembershipPackage.UNIT_MONTHS,
            'rack_rate': Decimal('9000.00'),
            'base_rate': Decimal('9000.00'),
            'tax_rate_percent': Decimal('18.00'),
            'program_type': 'PP',
            'session_limit': 12,
            'sort_order': 20,
            'is_active': True,
        },
    )
    return gp, pp


class MultiPlanInvoiceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='mpstaff', password='pass')
        self.gp, self.pp = _seed()

    def _request(self):
        rf = RequestFactory()
        request = rf.post('/members/add/')
        request.user = self.user

        def _get_response(_req):
            return None

        SessionMiddleware(_get_response).process_request(request)
        request.session.save()
        MessageMiddleware(_get_response).process_request(request)
        return request

    def _base(self, phone, **extra):
        start = date.today()
        d = {
            'name': 'Multi Plan Member',
            'first_name': 'Multi',
            'last_name': 'Plan',
            'phone': phone,
            'email': None,
            'gender': 'male',
            'dob': date(1995, 1, 1),
            'aadhaar_number': None,
            'referred_by': None,
            'reg_no_series': 'A',
            'months_duration': None,
            'membership_start_date': start,
            'membership_end_date': None,
            'add_on_days': 0,
            'rem_amount': Decimal('0'),
            'payment_method': 'CASH',
            'transaction_id': '',
            'apply_taxes': True,
            'generate_invoice': True,
            'add_pp': False,
        }
        d.update(extra)
        return d

    def test_gp_only_one_line(self):
        member, _ = create_member_from_cleaned_data(
            self._request(),
            self._base(
                '+919700000201',
                program_selection='GP',
                package=self.gp,
                package_id=self.gp.pk,
                amount=Decimal('3000.00'),
                membership_plan='Monthly',
            ),
        )
        payments = list(PaymentHistory.objects.filter(member=member))
        self.assertEqual(len(payments), 1)
        lines = list(payments[0].invoice_lines.all())
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0].program_type, 'GP')
        self.assertEqual(lines[0].amount, Decimal('3000.00'))
        ctx = _build_invoice_context(payments[0])
        self.assertEqual(len(ctx['invoice_lines']), 1)

    def test_pp_only_one_line(self):
        member, _ = create_member_from_cleaned_data(
            self._request(),
            self._base(
                '+919700000202',
                program_selection='PP',
                package=self.pp,
                package_id=self.pp.pk,
                amount=Decimal('9000.00'),
                membership_plan='Monthly',
            ),
        )
        payments = list(PaymentHistory.objects.filter(member=member))
        self.assertEqual(len(payments), 1)
        self.assertEqual(payments[0].payment_type, 'PP')
        self.assertEqual(payments[0].invoice_lines.count(), 1)

    def test_gp_plus_pp_one_bill_two_lines(self):
        start = date.today()
        member, url = create_member_from_cleaned_data(
            self._request(),
            self._base(
                '+919700000203',
                program_selection='GP',
                package=self.gp,
                package_id=self.gp.pk,
                amount=Decimal('3000.00'),
                membership_plan='Monthly',
                add_pp=True,
                pp_package=self.pp,
                pp_package_id=self.pp.pk,
                pp_amount=Decimal('9000.00'),
                pp_rem_amount=Decimal('0'),
                pp_start_date=start,
                pp_end_date=self.pp.compute_end_date(start),
                pp_plan='Monthly',
            ),
        )
        payments = list(PaymentHistory.objects.filter(member=member))
        self.assertEqual(len(payments), 1, 'GP+PP must share one PaymentHistory / Bill No')
        payment = payments[0]
        self.assertEqual(payment.amount, Decimal('12000.00'))
        self.assertTrue(payment.invoice_number)
        lines = list(payment.invoice_lines.order_by('line_no'))
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].program_type, 'GP')
        self.assertEqual(lines[1].program_type, 'PP')
        self.assertEqual(lines[0].amount + lines[1].amount, payment.amount)
        memberships = MemberMembership.objects.filter(member=member)
        self.assertEqual(memberships.filter(program_type='GP').count(), 1)
        self.assertEqual(memberships.filter(program_type='PP').count(), 1)
        ctx = _build_invoice_context(payment)
        self.assertEqual(len(ctx['invoice_lines']), 2)
        self.assertEqual(ctx['bill_no'], payment.invoice_number)
        total_lines = sum(
            Decimal(str(r['amount']).replace(',', '')) for r in ctx['invoice_lines']
        )
        self.assertEqual(total_lines, payment.amount)
        for row, line in zip(ctx['invoice_lines'], lines):
            expected_id = str(line.period_id or line.package_id or '—')
            self.assertEqual(row.get('plan_id'), expected_id)
            self.assertTrue(row.get('start_date'))
            self.assertTrue(row.get('end_date'))
        self.assertIn(str(member.pk), url or '')
        self.assertIn(str(payment.pk), url or '')
