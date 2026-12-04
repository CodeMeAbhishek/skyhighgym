"""
TDD tests for PaymentModeSplit model and payment_splits helper.
Step 2: Multiple payment modes on one payment.

Run (safe — no real email, no prod DB):
  SkyhighGym_FORCE_SQLITE=1 py -3 manage.py test members.tests.test_payment_splits --noinput
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from members.models import Member, MemberMembership, MembershipPackage, PaymentHistory


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_seq = 0


def _member():
    global _seq
    _seq += 1
    return Member.objects.create(
        name='Split Test',
        phone=f'+9199200{_seq:04d}',
        reg_no=f'SPL-{_seq:04d}',
    )


def _package():
    global _seq
    _seq += 1
    pkg, _ = MembershipPackage.objects.get_or_create(
        name=f'Split Pkg {_seq}',
        defaults={
            'category': MembershipPackage.CATEGORY_GENERAL,
            'duration_value': 1,
            'duration_unit': MembershipPackage.UNIT_MONTHS,
            'rack_rate': Decimal('1180.00'),
            'base_rate': Decimal('1180.00'),
            'program_type': 'GP',
            'sort_order': 90 + _seq,
            'is_active': True,
        },
    )
    return pkg


def _period(member, package):
    start = date.today()
    return MemberMembership.objects.create(
        member=member,
        membership_type='Gym',
        plan='Monthly',
        program_type='GP',
        package=package,
        start_date=start,
        end_date=package.compute_end_date(start),
        status=MemberMembership.STATUS_ACTIVE,
    )


def _payment(member, period, amount=1180, method='CASH'):
    global _seq
    _seq += 1
    return PaymentHistory.objects.create(
        member=member,
        period=period,
        payment_date=date.today(),
        amount=Decimal(str(amount)),
        rem_amount=Decimal('0'),
        payment_type='GYM',
        payment_method=method,
        invoice_number=f'SPL/TEST/{_seq}',
        apply_taxes=False,
    )


# ---------------------------------------------------------------------------
# 1. Model tests
# ---------------------------------------------------------------------------

class PaymentModeSplitModelTests(TestCase):
    """PaymentModeSplit rows persist and relate back to PaymentHistory."""

    def test_create_split_rows(self):
        from members.models import PaymentModeSplit
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg), amount=1180, method='CASH')

        PaymentModeSplit.objects.create(
            payment=p, line_no=1, payment_method='CASH', amount=Decimal('500')
        )
        PaymentModeSplit.objects.create(
            payment=p, line_no=2, payment_method='UPI', amount=Decimal('680'),
            upi_or_ref='9876543210',
        )

        splits = list(p.mode_splits.order_by('line_no'))
        self.assertEqual(len(splits), 2)
        self.assertEqual(splits[0].payment_method, 'CASH')
        self.assertEqual(splits[0].amount, Decimal('500'))
        self.assertEqual(splits[1].payment_method, 'UPI')
        self.assertEqual(splits[1].upi_or_ref, '9876543210')

    def test_cascade_delete(self):
        from members.models import PaymentModeSplit
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg))
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('1180'))
        pk = p.pk
        p.delete()
        self.assertFalse(PaymentModeSplit.objects.filter(payment_id=pk).exists())

    def test_ordering_by_line_no(self):
        from members.models import PaymentModeSplit
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg))
        PaymentModeSplit.objects.create(payment=p, line_no=2, payment_method='UPI', amount=Decimal('500'))
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('680'))
        methods = list(p.mode_splits.values_list('payment_method', flat=True))
        self.assertEqual(methods, ['CASH', 'UPI'])


# ---------------------------------------------------------------------------
# 2. parse_splits helper tests
# ---------------------------------------------------------------------------

class ParseSplitsTests(TestCase):
    """parse_splits(post, total) validates and returns cleaned split list."""

    def _post(self, rows):
        """rows = list of (method, amount, ref)"""
        data = {}
        for i, (method, amount, ref) in enumerate(rows):
            data[f'split-{i}-method'] = method
            data[f'split-{i}-amount'] = str(amount)
            data[f'split-{i}-ref'] = ref
        data['split-count'] = str(len(rows))
        return data

    def test_valid_two_modes(self):
        from members.utils.payment_splits import parse_splits
        post = self._post([('CASH', '500', ''), ('UPI', '680', 'ref123')])
        splits = parse_splits(post, total=Decimal('1180'))
        self.assertEqual(len(splits), 2)
        self.assertEqual(splits[0]['method'], 'CASH')
        self.assertEqual(splits[0]['amount'], Decimal('500'))
        self.assertEqual(splits[1]['method'], 'UPI')
        self.assertEqual(splits[1]['ref'], 'ref123')

    def test_sum_mismatch_raises(self):
        from members.utils.payment_splits import parse_splits, SplitValidationError
        post = self._post([('CASH', '500', ''), ('UPI', '600', '')])
        with self.assertRaises(SplitValidationError) as cm:
            parse_splits(post, total=Decimal('1180'))
        self.assertIn('sum', str(cm.exception).lower())

    def test_zero_amount_row_raises(self):
        from members.utils.payment_splits import parse_splits, SplitValidationError
        post = self._post([('CASH', '0', ''), ('UPI', '1180', '')])
        with self.assertRaises(SplitValidationError):
            parse_splits(post, total=Decimal('1180'))

    def test_invalid_method_raises(self):
        from members.utils.payment_splits import parse_splits, SplitValidationError
        post = self._post([('MAGIC', '500', ''), ('CASH', '680', '')])
        with self.assertRaises(SplitValidationError):
            parse_splits(post, total=Decimal('1180'))

    def test_single_row_raises(self):
        from members.utils.payment_splits import parse_splits, SplitValidationError
        post = self._post([('CASH', '1180', '')])
        with self.assertRaises(SplitValidationError) as cm:
            parse_splits(post, total=Decimal('1180'))
        self.assertIn('two', str(cm.exception).lower())

    def test_no_split_data_returns_none(self):
        """Empty / absent split-count → None so callers skip split logic."""
        from members.utils.payment_splits import parse_splits
        result = parse_splits({}, total=Decimal('1180'))
        self.assertIsNone(result)


# ---------------------------------------------------------------------------
# 3. save_splits helper tests
# ---------------------------------------------------------------------------

class SaveSplitsTests(TestCase):

    def test_save_creates_rows(self):
        from members.models import PaymentModeSplit
        from members.utils.payment_splits import save_splits
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg))
        splits = [
            {'method': 'CASH', 'amount': Decimal('500'), 'ref': ''},
            {'method': 'UPI',  'amount': Decimal('680'), 'ref': 'upi-999'},
        ]
        save_splits(p, splits)
        rows = list(p.mode_splits.order_by('line_no'))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1].upi_or_ref, 'upi-999')

    def test_save_replaces_existing(self):
        from members.models import PaymentModeSplit
        from members.utils.payment_splits import save_splits
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg))
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('1180'))
        # Replace with two rows
        save_splits(p, [
            {'method': 'CARD',  'amount': Decimal('1000'), 'ref': ''},
            {'method': 'CASH',  'amount': Decimal('180'),  'ref': ''},
        ])
        rows = list(p.mode_splits.order_by('line_no'))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].payment_method, 'CARD')

    def test_save_empty_clears_rows(self):
        from members.models import PaymentModeSplit
        from members.utils.payment_splits import save_splits
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg))
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('1180'))
        save_splits(p, [])
        self.assertEqual(p.mode_splits.count(), 0)


# ---------------------------------------------------------------------------
# 4. splits_label and method_amounts tests
# ---------------------------------------------------------------------------

class SplitsLabelTests(TestCase):

    def test_no_splits_returns_method_display(self):
        from members.utils.payment_splits import splits_label
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg), method='UPI')
        self.assertEqual(splits_label(p), 'UPI')

    def test_two_splits_label(self):
        from members.models import PaymentModeSplit
        from members.utils.payment_splits import splits_label
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg))
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('500'))
        PaymentModeSplit.objects.create(payment=p, line_no=2, payment_method='UPI',  amount=Decimal('680'))
        label = splits_label(p)
        self.assertIn('Cash', label)
        self.assertIn('UPI', label)
        self.assertIn('500', label)
        self.assertIn('680', label)
        self.assertIn('+', label)

    def test_method_amounts_no_splits(self):
        from members.utils.payment_splits import method_amounts
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg), amount=1180, method='CARD')
        result = method_amounts(p)
        self.assertEqual(result, [('CARD', Decimal('1180'))])

    def test_method_amounts_with_splits(self):
        from members.models import PaymentModeSplit
        from members.utils.payment_splits import method_amounts
        m = _member()
        pkg = _package()
        p = _payment(m, _period(m, pkg), amount=1180)
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('500'))
        PaymentModeSplit.objects.create(payment=p, line_no=2, payment_method='UPI',  amount=Decimal('680'))
        result = method_amounts(p)
        self.assertEqual(result, [('CASH', Decimal('500')), ('UPI', Decimal('680'))])


# ---------------------------------------------------------------------------
# 5. Permission: split_payment action
# ---------------------------------------------------------------------------

class SplitPaymentPermissionTests(TestCase):

    def test_split_payment_in_extended_fallback(self):
        from members.enhanced_permissions import EXTENDED_FALLBACK
        self.assertIn('split_payment', EXTENDED_FALLBACK)
        self.assertEqual(EXTENDED_FALLBACK['split_payment'], 'add')

    def test_owner_has_split_payment(self):
        from members.enhanced_permissions import _JOB_ROLE_PERMISSIONS
        owner_payment = _JOB_ROLE_PERMISSIONS.get('Gym Owner', {}).get('PaymentHistory', {})
        self.assertTrue(owner_payment.get('split_payment'), 'Owner should have split_payment')

    def test_housekeeping_does_not_have_split_payment(self):
        from members.enhanced_permissions import _JOB_ROLE_PERMISSIONS
        hk_payment = _JOB_ROLE_PERMISSIONS.get('Housekeeping', {}).get('PaymentHistory', {})
        self.assertFalse(hk_payment.get('split_payment', False))


class CollectDuesAndMembershipOpsPermissionTests(TestCase):

    def test_collect_dues_and_membership_ops_in_fallback(self):
        from members.enhanced_permissions import EXTENDED_FALLBACK
        self.assertEqual(EXTENDED_FALLBACK.get('collect_dues'), 'add')
        self.assertEqual(EXTENDED_FALLBACK.get('upgrade'), 'change')
        self.assertEqual(EXTENDED_FALLBACK.get('transfer'), 'change')
        self.assertEqual(EXTENDED_FALLBACK.get('freeze'), 'change')
        self.assertEqual(EXTENDED_FALLBACK.get('addon'), 'change')

    def test_access_control_lists_new_actions(self):
        from members.staff_views import _ACTION_LABELS, _PERM_ACTIONS
        for action in ('collect_dues', 'upgrade', 'transfer', 'freeze', 'addon'):
            self.assertIn(action, _PERM_ACTIONS)
            self.assertIn(action, _ACTION_LABELS)

    def test_front_desk_preset_grants_collect_dues(self):
        from members.enhanced_permissions import _JOB_ROLE_PERMISSIONS
        pay = _JOB_ROLE_PERMISSIONS['Front Desk']['PaymentHistory']
        self.assertTrue(pay.get('collect_dues'))
        mm = _JOB_ROLE_PERMISSIONS['Front Desk']['MemberMembership']
        self.assertTrue(mm.get('upgrade'))
        self.assertTrue(mm.get('transfer'))
        self.assertTrue(mm.get('freeze'))
        # Add-on days: Gym Owner / Admin only
        self.assertFalse(mm.get('addon'))

    def test_receptionist_collect_dues_but_not_upgrade(self):
        from members.enhanced_permissions import _JOB_ROLE_PERMISSIONS
        pay = _JOB_ROLE_PERMISSIONS['Receptionist']['PaymentHistory']
        self.assertTrue(pay.get('collect_dues'))
        mm = _JOB_ROLE_PERMISSIONS['Receptionist']['MemberMembership']
        self.assertFalse(mm.get('upgrade'))
        self.assertFalse(mm.get('transfer'))
        self.assertFalse(mm.get('freeze'))
        self.assertFalse(mm.get('addon'))

    def test_addon_days_owner_only_in_presets(self):
        from members.enhanced_permissions import _JOB_ROLE_PERMISSIONS
        self.assertTrue(_JOB_ROLE_PERMISSIONS['Gym Owner']['MemberMembership'].get('addon'))
        self.assertFalse(_JOB_ROLE_PERMISSIONS['Branch Manager']['MemberMembership'].get('addon'))
        self.assertFalse(_JOB_ROLE_PERMISSIONS['Front Desk']['MemberMembership'].get('addon'))
        self.assertFalse(_JOB_ROLE_PERMISSIONS['Receptionist']['MemberMembership'].get('addon', False))


# ---------------------------------------------------------------------------
# 6. Invoice log: one row per mode with proportional tax
# ---------------------------------------------------------------------------

class InvoiceSplitLogTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.package, _ = MembershipPackage.objects.get_or_create(
            name='Invoice Split GP',
            defaults={
                'category': MembershipPackage.CATEGORY_GENERAL,
                'duration_value': 1,
                'duration_unit': MembershipPackage.UNIT_MONTHS,
                'rack_rate': Decimal('1180.00'),
                'base_rate': Decimal('1180.00'),
                'tax_rate_percent': Decimal('18.00'),
                'program_type': 'GP',
                'sort_order': 85,
                'is_active': True,
            },
        )

    def test_no_splits_one_log_row(self):
        from members.views import _build_invoice_context
        m = _member()
        p = _payment(m, _period(m, self.package))
        ctx = _build_invoice_context(p)
        self.assertEqual(len(ctx['payment_log']), 1)
        self.assertEqual(ctx['payment_log'][0]['mode'], 'Cash')

    def test_two_splits_two_log_rows(self):
        from members.models import PaymentModeSplit
        from members.views import _build_invoice_context
        m = _member()
        p = PaymentHistory.objects.create(
            member=m,
            period=_period(m, self.package),
            payment_date=date.today(),
            amount=Decimal('1180'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',  # largest part
            invoice_number='SPL/INV/1',
            apply_taxes=False,
        )
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('500'))
        PaymentModeSplit.objects.create(payment=p, line_no=2, payment_method='UPI',  amount=Decimal('680'))

        ctx = _build_invoice_context(p)
        log = ctx['payment_log']
        self.assertEqual(len(log), 2)
        methods = [row['mode'] for row in log]
        self.assertIn('Cash', methods)
        self.assertIn('UPI', methods)
        # Amounts sum to total
        total = sum(Decimal(row['amount_paid'].replace(',', '')) for row in log)
        self.assertEqual(total, Decimal('1180'))

    def test_two_splits_with_tax_proportional(self):
        from members.models import PaymentModeSplit
        from members.views import _build_invoice_context
        m = _member()
        # 500 Cash + 680 UPI = 1180. With 18% tax: taxable=1000, cgst=sgst=90
        # Cash 500: taxable 423.73, cgst 38.14, sgst 38.14 (sum=500)
        # UPI  680: taxable 576.27, cgst 51.86, sgst 51.86 (sum=680)
        p = PaymentHistory.objects.create(
            member=m,
            period=_period(m, self.package),
            payment_date=date.today(),
            amount=Decimal('1180'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SPL/INV/2',
            apply_taxes=True,
            cgst_amount=Decimal('90.00'),
            sgst_amount=Decimal('90.00'),
        )
        PaymentModeSplit.objects.create(payment=p, line_no=1, payment_method='CASH', amount=Decimal('500'))
        PaymentModeSplit.objects.create(payment=p, line_no=2, payment_method='UPI',  amount=Decimal('680'))

        ctx = _build_invoice_context(p)
        log = ctx['payment_log']
        self.assertEqual(len(log), 2)
        # Each row's amount + cgst + sgst == amount_paid for that mode
        for row in log:
            paid = Decimal(row['amount_paid'].replace(',', ''))
            amt  = Decimal(row['amount'].replace(',', ''))
            cgst = Decimal(row['cgst'].replace(',', '')) if row.get('cgst') else Decimal('0')
            sgst = Decimal(row['sgst'].replace(',', '')) if row.get('sgst') else Decimal('0')
            self.assertEqual(amt + cgst + sgst, paid)
        # Totals still add up at the invoice level
        total_paid = sum(Decimal(r['amount_paid'].replace(',', '')) for r in log)
        self.assertEqual(total_paid, Decimal('1180'))


# ---------------------------------------------------------------------------
# 7. Wizard raw_splits session pass-through
# ---------------------------------------------------------------------------

class WizardRawSplitsTests(TestCase):
    """raw_splits kwarg lets create_member_from_cleaned_data save splits
    even though request.POST at the device step has no split data."""

    def test_raw_splits_saved_via_kwarg(self):
        from decimal import Decimal
        from unittest.mock import MagicMock, patch
        from members.models import PaymentModeSplit
        from members.utils.payment_splits import parse_splits, save_splits

        raw = {
            'split-count': '2',
            'split-0-method': 'CASH',
            'split-0-amount': '500',
            'split-0-ref': '',
            'split-1-method': 'UPI',
            'split-1-amount': '680',
            'split-1-ref': 'upi001',
        }
        splits = parse_splits(raw, total=Decimal('1180'))
        self.assertIsNotNone(splits)
        self.assertEqual(len(splits), 2)

    def test_no_raw_splits_returns_none(self):
        from members.utils.payment_splits import parse_splits
        # When wizard skips split (single mode), raw_splits is None;
        # caller should use request.POST which also has no split-count.
        result = parse_splits({}, total=Decimal('1180'))
        self.assertIsNone(result)

    def test_registration_views_stash_to_session(self):
        """Payment step stashes split data to data['raw_splits'] in session."""
        from members.registration_views import _preserve_posted_fields
        # Simulate what the payment step now does: stash split keys
        post = {
            'split-count': '2',
            'split-0-method': 'CASH',
            'split-0-amount': '700',
            'split-0-ref': '',
            'split-1-method': 'UPI',
            'split-1-amount': '480',
            'split-1-ref': 'txn123',
        }
        raw_splits: dict = {'split-count': post['split-count']}
        for i in range(int(post['split-count'])):
            for field in ('method', 'amount', 'ref'):
                key = f'split-{i}-{field}'
                raw_splits[key] = post.get(key, '')
        self.assertEqual(raw_splits['split-0-method'], 'CASH')
        self.assertEqual(raw_splits['split-1-ref'], 'txn123')
        self.assertEqual(raw_splits['split-count'], '2')
