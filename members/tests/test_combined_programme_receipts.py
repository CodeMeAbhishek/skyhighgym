"""Combined GP + PP sale, due-date receipt, and programme lifecycle guards."""

from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    GymProfileSettings,
    Member,
    MemberMembership,
    MembershipPackage,
    PaymentHistory,
    PaymentInvoiceLine,
    ScheduledDeviceBlock,
)
from members.utils.member_create import create_member_from_cleaned_data
from members.utils.scheduled_blocks import (
    execute_pending_scheduled_blocks,
    schedule_block_for_membership,
    schedule_block_for_payment_due,
)
from members.views import _build_invoice_context


def _packages():
    gp, _ = MembershipPackage.objects.get_or_create(
        name='Combo GP 6M',
        defaults={
            'category': MembershipPackage.CATEGORY_GENERAL,
            'duration_value': 6,
            'duration_unit': MembershipPackage.UNIT_MONTHS,
            'rack_rate': Decimal('9000.00'),
            'base_rate': Decimal('1000.00'),
            'program_type': 'GP',
            'session_limit': 30,
            'sort_order': 11,
            'is_active': True,
        },
    )
    pp, _ = MembershipPackage.objects.get_or_create(
        name='Combo PP 3M',
        defaults={
            'category': MembershipPackage.CATEGORY_PT,
            'duration_value': 3,
            'duration_unit': MembershipPackage.UNIT_MONTHS,
            'rack_rate': Decimal('24000.00'),
            'base_rate': Decimal('1000.00'),
            'program_type': 'PP',
            'session_limit': 36,
            'sort_order': 21,
            'is_active': True,
        },
    )
    return gp, pp


@override_settings(
    DEVICE_COMMANDS_LIVE=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class CombinedCartSaleTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('combo_admin', 'combo@example.com', 'pass')
        self.client.force_login(self.admin)
        self.gp, self.pp = _packages()
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_block_on_expiry = True
        gym.save()

    def test_wizard_allows_general_and_personal_together(self):
        resp = self.client.get(reverse('members:member_add'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertNotIn('name="sale_plan_radio"', html)
        self.assertIn('js-plan-radio', html)
        self.assertIn('name="pp_amount"', html)

    def test_renew_form_allows_general_and_personal_together(self):
        member = Member.objects.create(
            name='Renew Combo', phone='+919700001001', reg_no='RC1',
        )
        resp = self.client.get(reverse('members:renew_member', args=[member.pk]))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertNotIn('name="sale_plan_radio"', html)
        self.assertIn('js-plan-radio', html)

    def test_wizard_post_creates_two_memberships_one_bill(self):
        start = date.today()
        due = start + timedelta(days=30)
        resp = self.client.post(reverse('members:member_add'), {
            'first_name': 'Combo',
            'last_name': 'Sale',
            'gender': 'male',
            'dob': '1994-01-01',
            'phone': '9700001002',
            'reg_no_series': 'A',
            'program_selection': 'GP',
            'package': self.gp.pk,
            'membership_start_date': start.isoformat(),
            'add_on_days': '0',
            'add_pp': 'on',
            'pp_package': self.pp.pk,
            'pp_start_date': start.isoformat(),
            'amount': '21000.00',
            'rem_amount': '12000.00',
            'rem_amount_due_date': due.isoformat(),
            'pp_amount': '24000.00',
            'payment_method': 'CARD',
            'discount_amount': '0',
            'comments': '',
        })
        self.assertEqual(resp.status_code, 302, getattr(resp, 'content', b'')[:500])
        member = Member.objects.get(phone='+919700001002')
        self.assertEqual(MemberMembership.objects.filter(member=member, program_type='GP').count(), 1)
        self.assertEqual(MemberMembership.objects.filter(member=member, program_type='PP').count(), 1)
        payments = list(PaymentHistory.objects.filter(member=member, refers_to__isnull=True))
        self.assertEqual(len(payments), 1)
        payment = payments[0]
        self.assertEqual(payment.amount, Decimal('21000.00'))
        self.assertEqual(payment.rem_amount, Decimal('12000.00'))
        self.assertEqual(payment.rem_amount_due_date, due)
        lines = list(payment.invoice_lines.order_by('line_no'))
        self.assertEqual(len(lines), 2)
        self.assertEqual({line.program_type for line in lines}, {'GP', 'PP'})
        self.assertEqual(sum((line.amount for line in lines), Decimal('0')), Decimal('33000.00'))

    def test_renew_post_creates_two_memberships_one_bill(self):
        member = Member.objects.create(
            name='Resale Combo', phone='+919700001003', reg_no='RC3',
        )
        start = date.today()
        due = start + timedelta(days=20)
        resp = self.client.post(reverse('members:renew_member', args=[member.pk]), {
            'program_selection': 'GP',
            'package': self.gp.pk,
            'renewal_start_date': start.isoformat(),
            'add_on_days': '0',
            'add_pp': 'on',
            'pp_package': self.pp.pk,
            'pp_start_date': start.isoformat(),
            'amount': '21000.00',
            'rem_amount': '12000.00',
            'rem_amount_due_date': due.isoformat(),
            'pp_amount': '24000.00',
            'payment_method': 'CARD',
            'phone': '9700001003',
        })
        self.assertEqual(resp.status_code, 302, getattr(resp, 'content', b'')[:800])
        self.assertEqual(MemberMembership.objects.filter(member=member).count(), 2)
        payments = list(PaymentHistory.objects.filter(member=member, refers_to__isnull=True))
        self.assertEqual(len(payments), 1)
        self.assertEqual(payments[0].invoice_lines.count(), 2)
        self.assertEqual(payments[0].amount, Decimal('21000.00'))
        self.assertEqual(payments[0].rem_amount, Decimal('12000.00'))


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class DueDateReceiptTests(TestCase):
    def setUp(self):
        self.gp, self.pp = _packages()
        self.member = Member.objects.create(
            name='Due Date Member', phone='+919700001010', reg_no='DD1',
        )
        start = date(2026, 12, 21)
        self.period = MemberMembership.objects.create(
            member=self.member,
            package=self.pp,
            membership_type='Personal Programme',
            program_type='PP',
            plan='Quarterly',
            start_date=start,
            end_date=self.pp.compute_end_date(start),
            status=MemberMembership.STATUS_ACTIVE,
        )

    def _payment(self, *, rem, due=None, amount='12000.00'):
        return PaymentHistory.objects.create(
            member=self.member,
            period=self.period,
            payment_date=date(2026, 12, 21),
            invoice_date=date(2026, 12, 21),
            amount=Decimal(amount),
            rem_amount=Decimal(rem),
            rem_amount_due_date=due,
            payment_type='PP',
            payment_method='CARD',
            invoice_number='SHGF/2026-27/DUE1',
            generate_invoice=True,
        )

    def test_due_date_printed_when_balance_remains(self):
        payment = self._payment(rem='12000.00', due=date(2027, 1, 19))
        ctx = _build_invoice_context(payment)
        self.assertEqual(ctx.get('due_date_display'), '19-01-2027')
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertIn('Due Date:', html)
        self.assertIn('19-01-2027', html)
        balance_at = html.find('Balance Amount:')
        due_at = html.find('Due Date:')
        self.assertGreater(due_at, balance_at)

    def test_due_date_omitted_when_balance_zero(self):
        payment = self._payment(rem='0', due=date(2027, 1, 19), amount='24000.00')
        ctx = _build_invoice_context(payment)
        self.assertFalse(ctx.get('due_date_display'))
        html = render_to_string('members/_invoice_document.html', ctx)
        self.assertNotIn('Due Date:', html)

    def test_paid_single_plan_markup_has_no_due_date_row(self):
        payment = self._payment(rem='0', amount='24000.00')
        html = render_to_string('members/_invoice_document.html', _build_invoice_context(payment))
        self.assertIn('Balance Amount:', html)
        self.assertNotIn('Due Date:', html)
        self.assertIn('Authorized by:', html)
        self.assertIn('Member signature:', html)


@override_settings(DEVICE_COMMANDS_LIVE=False)
class CombinedLifecycleTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('life_admin', 'life@example.com', 'pass')
        self.client.force_login(self.admin)
        self.gp, self.pp = _packages()
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_block_on_expiry = True
        gym.auto_enroll_on_transfer = True
        gym.device_block_grace_days = 0
        gym.allow_delete_membership = True
        gym.allow_transfer_membership = True
        gym.save()
        self.today = timezone.localdate()
        self.member = Member.objects.create(
            name='Life Combo', phone='+919700001020', reg_no='LC1',
        )
        self.gp_period = MemberMembership.objects.create(
            member=self.member,
            package=self.gp,
            membership_type='Gym',
            program_type='GP',
            plan='Half Yearly',
            start_date=self.today,
            end_date=self.today + timedelta(days=180),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.pp_period = MemberMembership.objects.create(
            member=self.member,
            package=self.pp,
            membership_type='Personal Programme',
            program_type='PP',
            plan='Quarterly',
            start_date=self.today,
            end_date=self.today + timedelta(days=90),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.gp_period,
            payment_date=self.today,
            amount=Decimal('21000.00'),
            rem_amount=Decimal('12000.00'),
            rem_amount_due_date=self.today + timedelta(days=30),
            payment_type='GYM',
            payment_method='CARD',
            invoice_number='SHGF/2026-27/LIFE1',
        )
        PaymentInvoiceLine.objects.create(
            payment=self.payment, period=self.gp_period, package=self.gp,
            line_no=1, plan_name=self.gp.name, program_type='GP',
            start_date=self.gp_period.start_date, end_date=self.gp_period.end_date,
            amount=Decimal('9000.00'),
        )
        PaymentInvoiceLine.objects.create(
            payment=self.payment, period=self.pp_period, package=self.pp,
            line_no=2, plan_name=self.pp.name, program_type='PP',
            start_date=self.pp_period.start_date, end_date=self.pp_period.end_date,
            amount=Decimal('24000.00'),
        )

    def test_unpaid_combined_balance_schedules_payment_due_block(self):
        row = schedule_block_for_payment_due(self.payment)
        self.assertIsNotNone(row)
        self.assertEqual(row.payment_id, self.payment.pk)
        self.assertEqual(row.status, ScheduledDeviceBlock.STATUS_PENDING)

    def test_expiry_uses_later_active_end_date(self):
        schedule_block_for_membership(self.pp_period)
        pending = ScheduledDeviceBlock.objects.filter(
            member=self.member,
            kind=ScheduledDeviceBlock.KIND_MEMBERSHIP_EXPIRY,
            status=ScheduledDeviceBlock.STATUS_PENDING,
        )
        self.assertEqual(pending.count(), 1)
        row = pending.get()
        self.assertEqual(row.membership_id, self.gp_period.pk)
        self.assertEqual(
            timezone.localtime(row.scheduled_at).date(),
            self.gp_period.end_date + timedelta(days=1),
        )

    def test_expiry_fire_does_not_block_while_other_programme_active(self):
        self.pp_period.end_date = self.today - timedelta(days=1)
        self.pp_period.status = MemberMembership.STATUS_EXPIRED
        self.pp_period.save(update_fields=['end_date', 'status'])
        ScheduledDeviceBlock.objects.create(
            member=self.member,
            membership=self.pp_period,
            kind=ScheduledDeviceBlock.KIND_MEMBERSHIP_EXPIRY,
            scheduled_at=timezone.now() - timedelta(hours=1),
            status=ScheduledDeviceBlock.STATUS_PENDING,
        )
        execute_pending_scheduled_blocks()
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_device_blocked)

    def test_upgrade_fallback_does_not_take_other_programme_money(self):
        from members.membership_upgrade import period_paid_total

        self.gp.rack_rate = Decimal('0.00')
        self.gp.save(update_fields=['rack_rate'])
        # Combined paid covers both programmes; GP fallback must not swallow PP money.
        gp_paid = period_paid_total(self.gp_period)
        self.assertLessEqual(gp_paid, Decimal('9000.00'))

    def test_transfer_one_programme_keeps_shared_payment_and_source_access(self):
        target = Member.objects.create(
            name='Target Combo', phone='+919700001021', reg_no='LC2',
        )
        url = reverse(
            'members:transfer_membership',
            args=[self.member.pk, self.gp_period.pk],
        )
        resp = self.client.post(url, {
            'target_member': target.pk,
            'start_date': self.gp_period.start_date.strftime('%d-%m-%Y'),
            'end_date': self.gp_period.end_date.strftime('%d-%m-%Y'),
            'fee_amount': '0',
            'payment_method': 'CASH',
            'notes': '',
        })
        self.assertEqual(resp.status_code, 302)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.member_id, self.member.pk)
        self.assertEqual(self.payment.period_id, self.pp_period.pk)
        self.assertEqual(self.payment.amount, Decimal('21000.00'))
        gp_line = PaymentInvoiceLine.objects.get(payment=self.payment, program_type='GP')
        self.assertNotEqual(gp_line.period_id, self.gp_period.pk)
        pp_line = PaymentInvoiceLine.objects.get(payment=self.payment, program_type='PP')
        self.assertEqual(pp_line.period_id, self.pp_period.pk)
        from members.models import DeviceCommandLog
        self.assertFalse(
            DeviceCommandLog.objects.filter(
                member=self.member, action=DeviceCommandLog.ACTION_DELETE,
            ).exists()
        )

    def test_convert_one_programme_does_not_flip_combined_payment(self):
        url = reverse(
            'members:convert_membership',
            args=[self.member.pk, self.pp_period.pk],
        )
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 302)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.payment_type, 'GYM')
        self.assertEqual(self.payment.amount, Decimal('21000.00'))
        gp_line = PaymentInvoiceLine.objects.get(payment=self.payment, line_no=1)
        self.assertEqual(gp_line.program_type, 'GP')
        pp_line = PaymentInvoiceLine.objects.get(payment=self.payment, line_no=2)
        self.assertEqual(pp_line.program_type, 'GP')

    def test_delete_one_programme_keeps_shared_payment(self):
        url = reverse(
            'members:delete_membership',
            args=[self.member.pk, self.gp_period.pk],
        )
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, 302)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.amount, Decimal('21000.00'))
        self.assertEqual(self.payment.member_id, self.member.pk)
        self.assertFalse(
            PaymentInvoiceLine.objects.filter(payment=self.payment, program_type='GP').exists()
        )
        self.assertTrue(
            PaymentInvoiceLine.objects.filter(
                payment=self.payment, period=self.pp_period,
            ).exists()
        )
        self.assertTrue(
            MemberMembership.objects.filter(pk=self.pp_period.pk).exists()
        )
        from members.models import DeviceCommandLog
        self.assertFalse(
            DeviceCommandLog.objects.filter(
                member=self.member, action=DeviceCommandLog.ACTION_BLOCK,
            ).exists()
        )
