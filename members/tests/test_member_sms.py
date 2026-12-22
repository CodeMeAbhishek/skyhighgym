"""TextBee member SMS gates: Allow SMS, SMS_LIVE allowlist, sale/due/birthday hooks."""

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
from members.utils.member_notify import (
    notify_after_sale,
    run_birthday_sms,
    run_due_sms,
)
from members.utils.member_sms import (
    KIND_BIRTHDAY,
    KIND_DUE,
    KIND_NEW,
    KIND_THANK_YOU,
    phone_allowed_for_sms,
    render_member_sms,
    send_member_sms,
)
from members.utils.textbee import TextBeeResult

User = get_user_model()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    TEXTBEE_API_KEY='test-key',
    TEXTBEE_DEVICE_ID='dev-1',
    SMS_LIVE=False,
    SMS_TEST_PHONES='9900001111',
)
class MemberSmsGateTests(TestCase):
    def setUp(self):
        self.profile = GymProfileSettings.load()
        self.profile.allow_sms = True
        self.profile.allow_email = True
        self.profile.allow_owner_sms = False
        self.profile.allow_owner_email = False
        # Gym Details fine gates must be on for SSOT (notify_gates)
        self.profile.notify_new_member = True
        self.profile.notify_payment_received = True
        self.profile.notify_membership_expiry = True
        self.profile.save()

        self.test_member = Member.objects.create(
            name='Test SMS Member',
            phone='+919900001111',
            reg_no='SMS-TEST-1',
            email='sms.test@example.com',
        )
        self.other_member = Member.objects.create(
            name='Live Member',
            phone='+919988776655',
            reg_no='SMS-LIVE-1',
            email='live@example.com',
        )
        self.package = MembershipPackage.objects.create(
            name='Gold Monthly',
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
            member=self.test_member,
            package=self.package,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=today,
            end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.test_member,
            period=self.membership,
            payment_date=today,
            amount=Decimal('1000'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
        )

    def test_allowlist_blocks_non_test_phone(self):
        self.assertTrue(phone_allowed_for_sms('+919900001111'))
        self.assertFalse(phone_allowed_for_sms('+919988776655'))

    @override_settings(SMS_LIVE=True, SMS_TEST_PHONES='')
    def test_sms_live_allows_any_phone(self):
        self.assertTrue(phone_allowed_for_sms('+919988776655'))

    def test_render_new_payment_copy(self):
        body = render_member_sms(
            KIND_NEW,
            {
                'NAME': 'Akshit',
                'AMOUNT': '1500',
                'PLAN': 'Gold',
                'DURATION': '1 Month',
                'START': '01-01-2026',
                'END': '31-01-2026',
            },
        )
        self.assertIn('Akshit', body)
        self.assertIn('Rs. 1500', body)
        self.assertIn('Skyhigh Gym and Fitness', body)
        self.assertNotIn('RZTECH', body)

    def test_professional_email_copy_differs_from_sms(self):
        """Member emails use branded copy; SMS stays short GymOWl text."""
        from members.utils.member_email import (
            KIND_BIRTHDAY,
            KIND_DUE,
            KIND_RENEW,
            KIND_THANK_YOU,
            KIND_UPGRADE,
            build_member_notify_context,
        )

        ctx = {
            'NAME': 'Nayan',
            'AMOUNT': '2000',
            'PLAN': 'Gold',
            'DURATION': '1 months',
            'START': '01-03-2026',
            'END': '31-03-2026',
            'GYM_PHONE': '9999999999',
            'DUE_DATE': '31-03-2026',
        }
        for kind in (
            KIND_NEW,
            KIND_RENEW,
            KIND_UPGRADE,
            KIND_THANK_YOU,
            KIND_DUE,
            KIND_BIRTHDAY,
        ):
            sms = render_member_sms(kind, ctx)
            email_ctx = build_member_notify_context(kind, ctx, invoice_attached=False)
            self.assertTrue(sms)
            self.assertTrue(email_ctx['subject_title'])
            self.assertTrue(email_ctx['intro'])
            self.assertNotEqual(sms.strip(), email_ctx['intro'].strip())

    @patch('members.utils.member_sms.send_sms')
    def test_send_when_allow_sms_and_test_phone(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b1')
        res = send_member_sms(
            self.test_member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key=str(self.payment.pk),
        )
        self.assertTrue(res.ok)
        mock_send.assert_called_once()
        sent_phone = mock_send.call_args[0][0]
        self.assertIn('9900001111', ''.join(c for c in sent_phone if c.isdigit()))
        self.assertTrue(
            MemberSmsLog.objects.filter(
                member=self.test_member, kind=KIND_NEW, ref_key=str(self.payment.pk)
            ).exists()
        )

    @patch('members.utils.member_sms.send_sms')
    def test_skip_when_allow_sms_off(self, mock_send):
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        res = send_member_sms(
            self.test_member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key='off-1',
        )
        self.assertTrue(res.skipped)
        self.assertEqual(res.reason, 'sms_gate_off')
        mock_send.assert_not_called()

    @patch('members.utils.member_sms.send_sms')
    def test_birthday_and_due_send_when_allow_sms_off(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='always-on')
        self.profile.allow_sms = False
        self.profile.allow_email = False
        self.profile.notify_membership_expiry = False
        self.profile.save(
            update_fields=['allow_sms', 'allow_email', 'notify_membership_expiry']
        )
        today = timezone.localdate()
        self.test_member.dob = today.replace(year=1990)
        self.test_member.save(update_fields=['dob'])
        self.membership.end_date = today + timedelta(days=7)
        self.membership.save(update_fields=['end_date'])

        payment = send_member_sms(
            self.test_member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key='off-pay',
        )
        self.assertTrue(payment.skipped)
        self.assertEqual(payment.reason, 'sms_gate_off')
        mock_send.assert_not_called()

        birthday_job = run_birthday_sms()
        due_job = run_due_sms(days_before=7)
        self.assertEqual(birthday_job['sent'], 1)
        self.assertEqual(birthday_job['email_sent'], 1)
        self.assertEqual(due_job['sent'], 1)
        self.assertEqual(mock_send.call_count, 2)
        self.assertTrue(
            MemberSmsLog.objects.filter(
                member=self.test_member, kind=KIND_BIRTHDAY, ref_key=str(today.year)
            ).exists()
        )
        self.assertTrue(
            MemberSmsLog.objects.filter(
                member=self.test_member,
                kind=KIND_DUE,
                ref_key=f'due:{self.membership.pk}:7:{self.membership.end_date.isoformat()}',
            ).exists()
        )

    @patch('members.utils.member_sms.send_sms')
    def test_skip_live_member_when_not_on_allowlist(self, mock_send):
        res = send_member_sms(
            self.other_member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key='other-1',
        )
        self.assertTrue(res.skipped)
        self.assertEqual(res.reason, 'not_on_allowlist')
        mock_send.assert_not_called()

    @patch('members.utils.member_sms.send_sms')
    def test_notify_after_sale_new_sends_payment_and_thank_you(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b2')
        out = notify_after_sale(
            self.test_member,
            kind='new',
            membership=self.membership,
            payment=self.payment,
        )
        self.assertTrue(out['sms'].ok)
        self.assertTrue(out['thank_you'].ok)
        self.assertEqual(mock_send.call_count, 2)
        kinds = set(
            MemberSmsLog.objects.filter(member=self.test_member).values_list('kind', flat=True)
        )
        self.assertEqual(kinds, {KIND_NEW, KIND_THANK_YOU})

    @patch('members.utils.member_sms.send_sms')
    def test_due_sms_for_members_ending_in_7_days(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='due1')
        target = timezone.localdate() + timedelta(days=7)
        self.membership.end_date = target
        self.membership.save(update_fields=['end_date'])
        result = run_due_sms(days_before=7)
        self.assertEqual(result['sent'], 1)
        mock_send.assert_called_once()
        self.assertTrue(
            MemberSmsLog.objects.filter(
                member=self.test_member,
                kind=KIND_DUE,
                ref_key=f'due:{self.membership.pk}:7:{target.isoformat()}',
            ).exists()
        )

    @patch('members.utils.member_sms.send_sms')
    def test_due_sms_default_runs_15_7_and_1_day_stages(self, mock_send):
        """Client requirement: expiry SMS at 15, 7, and 1 days before end_date."""
        mock_send.return_value = TextBeeResult(ok=True, batch_id='due-stage')
        today = timezone.localdate()
        pkg = self.membership.package
        common = dict(
            member=self.test_member,
            package=pkg,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=today,
            status=MemberMembership.STATUS_ACTIVE,
        )
        m15 = MemberMembership.objects.create(
            **common, end_date=today + timedelta(days=15),
        )
        m7 = MemberMembership.objects.create(
            **common, end_date=today + timedelta(days=7),
        )
        m1 = MemberMembership.objects.create(
            **common, end_date=today + timedelta(days=1),
        )
        # Old 7-day-only membership should not block the new stage keys.
        self.membership.end_date = today + timedelta(days=30)
        self.membership.save(update_fields=['end_date'])

        result = run_due_sms()
        self.assertEqual(result['sent'], 3)
        self.assertEqual(mock_send.call_count, 3)
        keys = set(
            MemberSmsLog.objects.filter(member=self.test_member, kind=KIND_DUE).values_list(
                'ref_key', flat=True
            )
        )
        self.assertIn(f'due:{m15.pk}:15:{(today + timedelta(days=15)).isoformat()}', keys)
        self.assertIn(f'due:{m7.pk}:7:{(today + timedelta(days=7)).isoformat()}', keys)
        self.assertIn(f'due:{m1.pk}:1:{(today + timedelta(days=1)).isoformat()}', keys)

        # Second run same day: stages dedupe (no extra sends).
        result2 = run_due_sms()
        self.assertEqual(result2['sent'], 0)
        self.assertEqual(mock_send.call_count, 3)

    @patch('members.utils.member_sms.send_sms')
    def test_birthday_sms(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='bd1')
        today = timezone.localdate()
        self.test_member.dob = today.replace(year=1990)
        self.test_member.save(update_fields=['dob'])
        result = run_birthday_sms()
        self.assertEqual(result['sent'], 1)
        self.assertTrue(
            MemberSmsLog.objects.filter(
                member=self.test_member,
                kind=KIND_BIRTHDAY,
                ref_key=str(today.year),
            ).exists()
        )


@override_settings(SECURE_SSL_REDIRECT=False)
class ConfigNotificationFlagsTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            'sms_cfg_owner', 'sms_cfg@example.com', 'pass'
        )
        self.client = Client()
        self.client.force_login(self.owner)
        self.profile = GymProfileSettings.load()

    def test_configuration_shows_and_saves_notification_flags(self):
        resp = self.client.get(reverse('members:gym_configuration_settings'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="allow_sms"')
        self.assertContains(resp, 'name="allow_email"')
        self.assertContains(resp, 'name="allow_owner_email"')
        self.assertContains(resp, 'name="allow_owner_login_email"')
        self.assertNotContains(resp, 'name="allow_owner_sms"')
        self.assertNotContains(resp, 'Data Hide')

        resp = self.client.post(
            reverse('members:gym_configuration_settings'),
            {
                'attendance_followup_days': '7',
                'allow_sms': '1',
                'allow_email': '1',
                'allow_owner_login_email': '1',
                # allow_owner_email unchecked
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.allow_sms)
        self.assertTrue(self.profile.allow_email)
        self.assertFalse(self.profile.allow_owner_email)
        self.assertTrue(self.profile.allow_owner_login_email)
