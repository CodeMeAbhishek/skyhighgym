"""Invoice desk actions: Email Invoice wording + manual SMS invoice button."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    GymProfileSettings,
    Member,
    MemberMembership,
    MemberSmsLog,
    MembershipPackage,
    PaymentHistory,
)
from members.utils.member_sms import KIND_BALANCE, KIND_NEW, KIND_RENEW, KIND_UPGRADE
from members.utils.textbee import TextBeeResult

User = get_user_model()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    TEXTBEE_API_KEY='test-key',
    TEXTBEE_DEVICE_ID='dev-1',
    SMS_LIVE=False,
    SMS_TEST_PHONES='9900002222',
    INVOICE_SHARE_BASE_URL='https://invoice.skyhighgym.fitness',
    INVOICE_SHARE_DAYS=7,
)
class InvoiceDeskSmsTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            'inv_sms_owner', 'inv_sms_owner@example.com', 'pass'
        )
        self.client = Client()
        self.client.force_login(self.owner)
        self.profile = GymProfileSettings.load()
        self.profile.allow_sms = True
        self.profile.notify_new_member = True
        self.profile.notify_payment_received = True
        self.profile.save()
        self.member = Member.objects.create(
            name='Desk Invoice Member',
            phone='+919900002222',
            email='desk.invoice@example.com',
            reg_no='INV-DESK-1',
        )
        self.package = MembershipPackage.objects.create(
            name='Desk Gold Monthly',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            category=MembershipPackage.CATEGORY_GENERAL,
            program_type='GP',
            is_active=True,
        )
        today = timezone.localdate()
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.package,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=today,
            end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=today,
            amount=Decimal('1000'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/DESK1',
        )

    def _invoice_url(self, payment=None):
        payment = payment or self.payment
        return reverse(
            'members:generate_invoice',
            args=[payment.member_id, payment.pk],
        )

    def _sms_url(self, payment=None):
        payment = payment or self.payment
        return reverse(
            'members:send_invoice_sms',
            args=[payment.member_id, payment.pk],
        )

    def test_invoice_page_says_email_invoice_not_send_invoice(self):
        html = self.client.get(self._invoice_url()).content.decode()
        self.assertIn('Email Invoice', html)
        self.assertNotIn('Send Invoice', html)
        self.assertIn('SMS Invoice', html)

    def test_sms_button_disabled_without_phone(self):
        self.member.phone = ''
        self.member.save(update_fields=['phone'])
        html = self.client.get(self._invoice_url()).content.decode()
        self.assertIn('Member has no phone on file', html)
        self.assertNotIn('id="openSendSmsConfirm"', html)

    def test_refund_invoice_hides_sms_button(self):
        refund = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=timezone.localdate(),
            amount=Decimal('100'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            refers_to=self.payment,
            invoice_number='SHGF/2026-27/DESK1R',
        )
        html = self.client.get(self._invoice_url(refund)).content.decode()
        self.assertNotIn('SMS Invoice', html)
        self.assertNotIn('id="openSendSmsConfirm"', html)

    @patch('members.utils.member_sms.send_sms')
    def test_manual_sms_sends_payment_copy_with_invoice_link(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='desk-1', message='ok')
        resp = self.client.post(self._sms_url(), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Invoice SMS sent to')
        self.assertEqual(mock_send.call_count, 1)
        body = mock_send.call_args[0][1]
        self.assertIn('Desk Invoice Member', body)
        self.assertIn('Invoice: https://invoice.skyhighgym.fitness/i/', body)
        self.assertTrue(
            MemberSmsLog.objects.filter(
                member=self.member, kind=KIND_NEW, ref_key=str(self.payment.pk)
            ).exists()
        )

    @patch('members.utils.member_sms.send_sms')
    def test_already_sent_requires_confirm_then_resends(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='desk-2', message='ok')
        first = self.client.post(self._sms_url(), follow=True)
        self.assertContains(first, 'Invoice SMS sent to')
        page = self.client.get(self._invoice_url()).content.decode()
        self.assertIn('already sent', page.lower())

        blocked = self.client.post(self._sms_url(), follow=True)
        self.assertContains(blocked, 'already sent')
        self.assertEqual(mock_send.call_count, 1)

        resent = self.client.post(
            self._sms_url(), {'confirm_resend': '1'}, follow=True
        )
        self.assertContains(resent, 'Invoice SMS sent to')
        self.assertEqual(mock_send.call_count, 2)
        self.assertEqual(
            MemberSmsLog.objects.filter(member=self.member, kind=KIND_NEW).count(),
            2,
        )

    @patch('members.utils.member_sms.send_sms')
    def test_allow_sms_off_does_not_send(self, mock_send):
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        resp = self.client.post(self._sms_url(), follow=True)
        self.assertContains(resp, 'SMS is turned off')
        mock_send.assert_not_called()

    def test_staff_without_invoice_permission_cannot_send_sms(self):
        staff = User.objects.create_user(
            'inv_sms_staff', 'inv_sms_staff@example.com', 'pass'
        )
        staff.is_staff = True
        staff.save(update_fields=['is_staff'])
        client = Client()
        client.force_login(staff)
        resp = client.post(self._sms_url())
        self.assertEqual(resp.status_code, 403)

    def test_sms_kind_follows_upgrade_balance_and_later_payment(self):
        from members.utils.invoice_sms import invoice_sms_kind_for_payment

        self.assertEqual(invoice_sms_kind_for_payment(self.payment), KIND_NEW)

        later = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=timezone.localdate(),
            amount=Decimal('1000'),
            rem_amount=Decimal('0'),
            payment_type='RESALE',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/DESK2',
        )
        self.assertEqual(invoice_sms_kind_for_payment(later), KIND_RENEW)

        upgrade = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=timezone.localdate(),
            amount=Decimal('500'),
            rem_amount=Decimal('0'),
            payment_type='UPGRADE',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/DESK3',
        )
        self.assertEqual(invoice_sms_kind_for_payment(upgrade), KIND_UPGRADE)

        balance = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=timezone.localdate(),
            amount=Decimal('200'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            clears_payment=self.payment,
            invoice_number='SHGF/2026-27/DESK4',
        )
        self.assertEqual(invoice_sms_kind_for_payment(balance), KIND_BALANCE)
