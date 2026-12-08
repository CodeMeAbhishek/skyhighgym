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

    def test_show_taxes_always_off_even_when_stamped(self):
        """GST removed — historical apply_taxes/CGST rows never surface on invoices."""
        with_taxes = self._payment(
            apply_taxes=True,
            cgst=Decimal('90.00'),
            sgst=Decimal('90.00'),
        )
        without_taxes = self._payment(apply_taxes=False, cgst=None, sgst=None)

        ctx_on = _build_invoice_context(with_taxes)
        ctx_off = _build_invoice_context(without_taxes)

        self.assertFalse(ctx_on['show_taxes'])
        self.assertEqual(ctx_on['document_title'], 'Invoice')
        self.assertEqual(ctx_on.get('cgst_amount'), '')
        self.assertEqual(ctx_on.get('sgst_amount'), '')

        self.assertFalse(ctx_off['show_taxes'])
        self.assertEqual(ctx_off['document_title'], 'Invoice')
        self.assertEqual(ctx_off.get('cgst_amount'), '')
        self.assertEqual(ctx_off.get('sgst_amount'), '')

    def test_invoice_html_never_shows_gst_or_cgst_sgst(self):
        payment = self._payment(
            apply_taxes=True,
            cgst=Decimal('90.00'),
            sgst=Decimal('90.00'),
            notes='AXIS QR',
        )
        ctx = _build_invoice_context(payment)
        html = render_to_string('members/_invoice_document.html', ctx)

        # Gym GSTIN prints when set; CGST/SGST stay off the face and payment log.
        from gym_manager.brand import gym_gstin
        if gym_gstin():
            self.assertIn('GST No', html)
            self.assertIn(gym_gstin(), html)
        self.assertNotIn('CGST', html)
        self.assertNotIn('SGST', html)
        self.assertNotIn('Tax Invoice', html)
        self.assertIn('Amount Paid', html)
        self.assertIn('Payable Amount', html)
        self.assertIn('BILL FROM', html)
        self.assertIn('BILL TO', html)
        self.assertIn('Plan Amount', html)
        self.assertIn('AXIS QR', html)
        self.assertIn('class="shg-inv__comment"', html)
        # Payment log has no tax columns.
        self.assertIn('Payment log', html)
        log_header = html[html.index('Payment log'):html.index('</thead>', html.index('Payment log'))]
        self.assertNotIn('CGST', log_header)
        self.assertNotIn('SGST', log_header)

    def test_invoice_shows_selected_plans_total(self):
        """GymOWl face: 'Selected Plans Total' = sum of the Plan Amount column."""
        payment = self._payment(apply_taxes=True, cgst=Decimal('90.00'), sgst=Decimal('90.00'))
        ctx = _build_invoice_context(payment)
        plan_sum = sum(
            Decimal(str(line['plan_amount']).replace(',', ''))
            for line in ctx['invoice_lines']
        )
        self.assertEqual(ctx['selected_plans_total'], f'{plan_sum:,.2f}')
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('Selected Plans Total:', html)
        self.assertIn(f"₹{ctx['selected_plans_total']}", html)

    def test_terms_numbered_points_get_hanging_rows(self):
        """GymOWl face: '1. text' lines print as number + hanging-indent text."""
        from members.templatetags.payment_tags import invoice_terms_rows

        rows = invoice_terms_rows(
            'RULES AND CONDITIONS\n1. Right of admission.\n'
            '  10. Long rule here\n\nNote : Consult your Physician.'
        )
        self.assertEqual(rows, [
            {'no': '', 'text': 'RULES AND CONDITIONS'},
            {'no': '1.', 'text': 'Right of admission.'},
            {'no': '10.', 'text': 'Long rule here'},
            {'no': '', 'text': 'Note : Consult your Physician.'},
        ])
        payment = self._payment(apply_taxes=False)
        ctx = _build_invoice_context(payment)
        ctx['terms_text'] = '1. Right of admission.'
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('<td class="shg-inv__term-no">1.</td>', html)

    def test_comment_prints_above_plan_table(self):
        """GymOWl face: 'Comment: <b>AXIS QR</b>' sits between parties and plans."""
        payment = self._payment(apply_taxes=False, notes='AXIS QR')
        html = render_to_string('members/_invoice_document.html', _build_invoice_context(payment))
        self.assertIn('Comment: <strong>AXIS QR</strong>', html)
        self.assertLess(html.index('Comment:'), html.index('Plan Name'))

    def test_internal_import_audit_lines_never_print_as_comment(self):
        """Import / reconcile audit trails live in notes but are not customer comments
        (they can name another member's phone number)."""
        payment = self._payment(apply_taxes=False, notes=(
            'AXIS QR\n'
            '[delta-import] Freed SHGF/2026-27/308 for GymOWl +919800000001; reassigned to SHGF/2026-27/317\n'
            '[import] Freed SHGF/2026-27/100 for GymOWl Test Member; reassigned to SHGF/2026-27/200\n'
            '[gymowl-dues-reconcile sync] SHGF/2026-27/9: rem 500→0'
        ))
        ctx = _build_invoice_context(payment)
        self.assertEqual(ctx['comments'], 'AXIS QR')

        only_audit = self._payment(apply_taxes=False, notes=(
            '[delta-import] Freed SHGF/2026-27/308 for GymOWl +919800000001; reassigned to SHGF/2026-27/317'
        ))
        ctx = _build_invoice_context(only_audit)
        self.assertEqual(ctx['comments'], '')
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertNotIn('Comment:', html)
        self.assertNotIn('+919800000001', html)

    def test_comment_print_toggle_on_invoice_page(self):
        """Checkbox (default on) decides whether the Comment prints; ?comment=0 starts it off."""
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        payment = self._payment(apply_taxes=False, notes='AXIS QR')
        admin = get_user_model().objects.create_superuser('inv_cmt', 'inv_cmt@example.com', 'x')
        self.client.force_login(admin)
        url = reverse('members:generate_invoice', args=[payment.member_id, payment.pk])

        on = self.client.get(url).content.decode()
        self.assertIn('id="invoiceShowComment" checked', on)
        self.assertIn('<div class="shg-inv__comment">Comment:', on)

        off = self.client.get(url + '?comment=0').content.decode()
        self.assertNotIn('id="invoiceShowComment" checked', off)
        self.assertIn('<div class="shg-inv__comment" hidden>Comment:', off)

    def test_comment_choice_reaches_email_and_whatsapp_pdf(self):
        from django.test import RequestFactory

        from members.views import _apply_invoice_comment_choice

        payment = self._payment(apply_taxes=False, notes='AXIS QR')
        rf = RequestFactory()
        for request, expected in (
            (rf.get('/x/'), 'AXIS QR'),                       # default: print it
            (rf.get('/x/', {'comment': '0'}), ''),            # email link
            (rf.post('/x/', {'comment': '0'}), ''),           # WhatsApp form
            (rf.post('/x/', {'comment': '1'}), 'AXIS QR'),
        ):
            ctx = _build_invoice_context(payment)
            _apply_invoice_comment_choice(ctx, request)
            self.assertEqual(ctx['comments'], expected)

    def test_email_whatsapp_pdf_renders_one_page(self):
        """xhtml2pdf cannot parse CSS var(): the emailed / WhatsApp PDF must still build."""
        import io

        from pypdf import PdfReader

        from members.utils.invoice_pdf import invoice_html_to_pdf

        payment = self._payment(apply_taxes=True, cgst=Decimal('90.00'), sgst=Decimal('90.00'),
                                notes='AXIS QR')
        ctx = _build_invoice_context(payment)
        ctx['terms_text'] = '\n'.join(f'{i}. Rule number {i} for members.' for i in range(1, 17))
        ctx['for_email'] = True
        html = render_to_string('members/invoice_email.html', ctx)
        self.assertNotIn('var(--', html)
        pdf = invoice_html_to_pdf(html)
        self.assertTrue(pdf.startswith(b'%PDF'))
        pages = PdfReader(io.BytesIO(pdf)).pages
        self.assertEqual(len(pages), 1)
        # Helvetica has no rupee glyph: the PDF spells it out instead of a black box.
        text = pages[0].extract_text()
        self.assertIn('Rs.1,180.00', text)
        self.assertNotIn('₹', text)

    def test_invoice_html_shows_member_email(self):
        payment = self._payment(apply_taxes=False, notes='')
        payment.member.email = 'member.invoice@example.com'
        payment.member.save(update_fields=['email'])
        ctx = _build_invoice_context(payment)
        self.assertEqual(ctx['client_email'], 'member.invoice@example.com')
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('member.invoice@example.com', html)

    def test_invoice_received_by_uses_payment_creator(self):
        from django.contrib.auth import get_user_model

        payment = self._payment(apply_taxes=False, notes='')
        staff = get_user_model().objects.create_user('inv_staff', password='x')
        payment.created_by = staff
        payment.save(update_fields=['created_by'])
        ctx = _build_invoice_context(payment)
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('Received by', html)
        self.assertEqual(ctx.get('payment_log', [{}])[0].get('received_by'), 'inv_staff')
        self.assertIn('inv_staff', html)

    def test_invoice_received_by_falls_back_without_creator(self):
        payment = self._payment(apply_taxes=False, notes='')
        ctx = _build_invoice_context(payment)
        received_by = ctx.get('payment_log', [{}])[0].get('received_by')
        self.assertTrue(received_by)
        self.assertNotEqual(received_by, 'Admin')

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

class InvoiceOwnPaymentTotalsTests(TestCase):
    """Each invoice prints only its own payment, and the totals box adds up."""

    @classmethod
    def setUpTestData(cls):
        cls.package, _ = MembershipPackage.objects.get_or_create(
            name='Invoice Totals GP',
            defaults={
                'category': MembershipPackage.CATEGORY_GENERAL,
                'duration_value': 1,
                'duration_unit': MembershipPackage.UNIT_MONTHS,
                'rack_rate': Decimal('1180.00'),
                'base_rate': Decimal('1180.00'),
                'program_type': 'GP',
                'sort_order': 98,
                'is_active': True,
            },
        )

    def _pay(self, member, period, amount, *, rem=0, coupon=None, bill, when=None):
        return PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=when or date.today(),
            amount=Decimal(str(amount)),
            rem_amount=Decimal(str(rem)),
            discount_amount=Decimal(str(coupon)) if coupon is not None else None,
            payment_type='GYM',
            payment_method='CASH',
            invoice_number=bill,
            apply_taxes=False,
        )

    def _totals(self, ctx):
        return (
            ctx['grand_total'],
            ctx['discount_display'],
            ctx['payable_amount'],
            ctx['amount_paid'],
            ctx['balance_amount'],
        )

    def _assert_adds_up(self, ctx):
        dec = lambda k: Decimal(ctx[k].replace(',', '')) if ctx.get(k) not in (None, '') else Decimal('0')
        tax = Decimal('0')
        if ctx.get('show_taxes'):
            tax = dec('cgst_amount') + dec('sgst_amount')
        self.assertEqual(
            dec('grand_total') - dec('discount_display') + dec('surcharge_display') + tax,
            dec('payable_amount'),
        )
        self.assertEqual(dec('payable_amount'), dec('amount_paid') + dec('balance_amount'))

    def _installments(self):
        """700 paid (+100 coupon, 380 due), then dues of 380 collected later."""
        member = _minimal_member()
        period = _period(member, self.package)
        first = self._pay(member, period, 700, rem=380, coupon=100, bill='TOT/1',
                          when=date(2026, 11, 1))
        second = self._pay(member, period, 380, rem=0, bill='TOT/2', when=date(2026, 11, 10))
        first.rem_amount = Decimal('0')  # what collect_member_dues does
        first.save(update_fields=['rem_amount'])
        return first, second

    def test_log_prints_only_this_payment(self):
        member = _minimal_member()
        old = self._pay(member, _period(member, self.package), 1180, bill='TOT/OLD',
                        when=date(2026, 1, 5))
        new = self._pay(member, _period(member, self.package), 1180, bill='TOT/NEW')
        first, second = self._installments()
        for payment in (old, new, first, second):
            log = _build_invoice_context(payment)['payment_log']
            self.assertEqual([row['id'] for row in log], [payment.pk])

    def test_first_receipt_balance_as_on_bill_date(self):
        first, _second = self._installments()
        ctx = _build_invoice_context(first)
        self.assertEqual(
            self._totals(ctx), ('1,180.00', '100.00', '1,080.00', '700.00', '380.00')
        )
        self._assert_adds_up(ctx)

    def test_first_receipt_current_balance(self):
        first, _second = self._installments()
        ctx = _build_invoice_context(first, balance_mode='current')
        self.assertEqual(
            self._totals(ctx), ('1,180.00', '100.00', '1,080.00', '1,080.00', '0.00')
        )
        self.assertIn('TOT/2', ctx['comments'])
        self.assertTrue(ctx['balance_mode_differs'])
        self.assertEqual([row['id'] for row in ctx['payment_log']], [first.pk])
        self._assert_adds_up(ctx)

    def test_balance_receipt_is_its_own_bill(self):
        _first, second = self._installments()
        ctx = _build_invoice_context(second)
        self.assertEqual(
            self._totals(ctx), ('380.00', '0.00', '380.00', '380.00', '0.00')
        )
        self.assertIn('TOT/1', ctx['comments'])
        self._assert_adds_up(ctx)

    def test_discount_is_list_minus_charged_without_tax(self):
        """GST removed — discount is commercial only; payment log has no tax cells."""
        package = MembershipPackage.objects.create(
            name='Invoice Tax GP',
            category=MembershipPackage.CATEGORY_GENERAL,
            duration_value=6,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            rack_rate=Decimal('11000.00'),
            base_rate=Decimal('11000.00'),
            program_type='GP',
            tax_rate_percent=Decimal('6.00'),
            sort_order=97,
            is_active=True,
        )
        member = _minimal_member()
        period = _period(member, package)
        payment = PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=date.today(),
            amount=Decimal('8500.00'),
            rem_amount=Decimal('0'),
            discount_amount=Decimal('2500.00'),
            payment_type='GYM',
            payment_method='CARD',
            invoice_number='TAX/1',
            apply_taxes=True,
            cgst_amount=Decimal('240.57'),
            sgst_amount=Decimal('240.56'),
        )
        ctx = _build_invoice_context(payment)
        dec = lambda k: Decimal(ctx[k].replace(',', ''))
        self._assert_adds_up(ctx)
        self.assertEqual(self._totals(ctx), ('11,000.00', '2,500.00', '8,500.00', '8,500.00', '0.00'))
        self.assertFalse(ctx['show_taxes'])
        self.assertEqual(ctx['cgst_amount'], '')
        self.assertEqual(ctx['sgst_amount'], '')
        row = ctx['payment_log'][0]
        self.assertNotIn('cgst', row)
        self.assertNotIn('sgst', row)
        paid = Decimal(row['amount_paid'].replace(',', ''))
        self.assertEqual(paid, dec('payable_amount'))

    def test_negotiated_price_shows_as_discount(self):
        member = _minimal_member()
        payment = self._pay(member, _period(member, self.package), 1000, bill='TOT/NEG')
        ctx = _build_invoice_context(payment)
        self.assertEqual(
            self._totals(ctx), ('1,180.00', '180.00', '1,000.00', '1,000.00', '0.00')
        )
        self._assert_adds_up(ctx)

    def test_invoice_screen_balance_toggle(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        first, _second = self._installments()
        admin = get_user_model().objects.create_superuser('inv_toggle', 'inv_toggle@example.com', 'x')
        self.client.force_login(admin)
        url = reverse('members:generate_invoice', args=[first.member_id, first.pk])

        issued = self.client.get(url)
        self.assertEqual(issued.context['balance_amount'], '380.00')
        self.assertContains(issued, 'invoice-balance-toggle')

        current = self.client.get(url + '?balance=current')
        self.assertEqual(current.context['balance_amount'], '0.00')
        self.assertEqual(current.context['amount_paid'], '1,080.00')

        bogus = self.client.get(url + '?balance=nope')
        self.assertEqual(bogus.context['balance_mode'], 'issued')


class HistoricalInvoiceAfterUpgradeTests(TestCase):
    """Reprint of an original sale must not use the upgraded live package."""

    def test_list_price_uses_invoice_line_package_not_live_period(self):
        from members.models import PaymentInvoiceLine
        from members.utils.invoice_lines import create_invoice_lines, line_spec_from_period

        monthly, _ = MembershipPackage.objects.get_or_create(
            name='Hist Inv Monthly',
            defaults={
                'category': MembershipPackage.CATEGORY_GENERAL,
                'duration_value': 1,
                'duration_unit': MembershipPackage.UNIT_MONTHS,
                'rack_rate': Decimal('4000.00'),
                'base_rate': Decimal('4000.00'),
                'tax_rate_percent': Decimal('0'),
                'program_type': 'GP',
                'sort_order': 91,
                'is_active': True,
            },
        )
        quarterly, _ = MembershipPackage.objects.get_or_create(
            name='Hist Inv Quarterly',
            defaults={
                'category': MembershipPackage.CATEGORY_GENERAL,
                'duration_value': 3,
                'duration_unit': MembershipPackage.UNIT_MONTHS,
                'rack_rate': Decimal('9000.00'),
                'base_rate': Decimal('9000.00'),
                'tax_rate_percent': Decimal('0'),
                'program_type': 'GP',
                'sort_order': 92,
                'is_active': True,
            },
        )
        member = _minimal_member()
        start = date(2026, 12, 5)
        period = MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            package=monthly,
            start_date=start,
            end_date=date(2027, 1, 5),
            status=MemberMembership.STATUS_ACTIVE,
        )
        sale = PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=start,
            amount=Decimal('4000.00'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/TEST/HIST-SALE',
        )
        create_invoice_lines(
            sale,
            [line_spec_from_period(period=period, amount=Decimal('4000.00'), package=monthly)],
        )
        # Simulate upgrade: live period now points at quarterly.
        period.package = quarterly
        period.plan = 'Quarterly'
        period.end_date = date(2027, 3, 5)
        period.save(update_fields=['package', 'plan', 'end_date'])
        PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=date(2026, 12, 7),
            amount=Decimal('3250.00'),
            payment_type='UPGRADE',
            payment_method='CASH',
            invoice_number='SHGF/TEST/HIST-UPG',
        )

        ctx = _build_invoice_context(sale)
        self.assertEqual(ctx['selected_plans_total'], '4,000.00')
        line = ctx['invoice_lines'][0]
        self.assertEqual(line['duration'], '1 Month')
        self.assertEqual(line['end_date'], '05-01-2027')
        stored = PaymentInvoiceLine.objects.get(payment=sale)
        self.assertEqual(stored.package_id, monthly.pk)
        self.assertEqual(stored.duration_label, '1 Month')

    def test_ensure_single_line_skips_historical_when_newer_sale_exists(self):
        from members.models import PaymentInvoiceLine
        from members.utils.invoice_lines import ensure_single_line_for_payment

        pkg, _ = MembershipPackage.objects.get_or_create(
            name='Ens Line GP',
            defaults={
                'category': MembershipPackage.CATEGORY_GENERAL,
                'duration_value': 3,
                'duration_unit': MembershipPackage.UNIT_MONTHS,
                'rack_rate': Decimal('9000.00'),
                'base_rate': Decimal('9000.00'),
                'tax_rate_percent': Decimal('0'),
                'program_type': 'GP',
                'sort_order': 93,
                'is_active': True,
            },
        )
        member = _minimal_member()
        start = date(2026, 12, 1)
        period = MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            plan='Quarterly',
            program_type='GP',
            package=pkg,
            start_date=start,
            end_date=date(2027, 3, 1),
            status=MemberMembership.STATUS_ACTIVE,
        )
        old = PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=start,
            amount=Decimal('3000.00'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/TEST/ENS-OLD',
        )
        PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=date(2026, 12, 7),
            amount=Decimal('2000.00'),
            payment_type='UPGRADE',
            payment_method='CASH',
            invoice_number='SHGF/TEST/ENS-NEW',
        )
        ensure_single_line_for_payment(old)
        self.assertFalse(PaymentInvoiceLine.objects.filter(payment=old).exists())
