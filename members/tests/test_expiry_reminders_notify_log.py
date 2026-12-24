"""Cron expiry job writes MemberNotifyLog for 7-day emails + owner digest."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from members.models import (
    GymProfileSettings,
    Member,
    MemberMembership,
    MemberNotifyLog,
    MembershipPackage,
)
from members.utils.expiry_reminders import run_expiry_reminders_job


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    SECURE_SSL_REDIRECT=False,
)
class ExpiryRemindersNotifyLogTests(TestCase):
    def setUp(self):
        profile = GymProfileSettings.load()
        profile.allow_email = True
        profile.allow_owner_email = True
        profile.notify_membership_expiry = True
        profile.allow_sms = False
        profile.save()

        self.pkg = MembershipPackage.objects.create(
            name='Test Pack',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            category=MembershipPackage.CATEGORY_GENERAL,
            program_type='GP',
            is_active=True,
        )
        self.member = Member.objects.create(
            name='Due Email Member',
            phone='+919988776655',
            email='due.member@example.com',
            reg_no='DEM001',
        )
        end = timezone.localdate() + timedelta(days=7)
        self.mship = MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=end - timedelta(days=30),
            end_date=end,
            status=MemberMembership.STATUS_ACTIVE,
        )

    @patch('members.utils.email_helpers.get_admin_emails', return_value=['owner@example.com'])
    @patch('members.utils.expiry_reminders.send_client_mail', return_value=1)
    @patch('members.utils.expiry_reminders.send_member_notify_email', return_value=True)
    @patch(
        'members.utils.expiry_reminders.run_due_sms',
        return_value={'sent': 0, 'skipped': 0, 'failed': 0},
    )
    def test_logs_member_due_email_and_owner_digest(
        self, _due, mock_email, mock_client_mail, _admins
    ):
        out = run_expiry_reminders_job()

        self.assertEqual(out['sms_birthday']['reason'], 'birthday_runs_on_own_cron')
        self.assertEqual(out['member_email']['sent'], 1)
        self.assertTrue(out['owner_digest']['sent'])
        mock_email.assert_called()
        mock_client_mail.assert_called()

        email_logs = MemberNotifyLog.objects.filter(
            member=self.member, channel='email', kind='due'
        )
        self.assertEqual(email_logs.count(), 1)
        row = email_logs.get()
        self.assertEqual(row.status, 'sent')
        self.assertTrue(row.ref_key.startswith('due-email:'))

        digest = MemberNotifyLog.objects.filter(
            channel='owner_email', kind='due', member__isnull=True
        )
        self.assertEqual(digest.count(), 1)
        self.assertEqual(digest.get().status, 'sent')
        self.assertTrue(digest.get().ref_key.startswith('owner-digest:'))

    @patch('members.utils.email_helpers.get_admin_emails', return_value=['owner@example.com'])
    @patch('members.utils.expiry_reminders.send_client_mail', return_value=1)
    @patch('members.utils.expiry_reminders.send_member_notify_email', return_value=True)
    @patch(
        'members.utils.expiry_reminders.run_due_sms',
        return_value={'sent': 0, 'skipped': 0, 'failed': 0},
    )
    def test_hidden_member_omitted_from_owner_digest(
        self, _due, _mock_email, mock_client_mail, _admins
    ):
        hidden = Member.all_objects.create(
            name='Hidden Due Member',
            phone='+919988776656',
            email='hidden.due@example.com',
            reg_no='DEM-HID',
            is_hidden=True,
        )
        MemberMembership.all_objects.create(
            member=hidden,
            package=self.pkg,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=self.mship.start_date,
            end_date=self.mship.end_date,
            status=MemberMembership.STATUS_ACTIVE,
        )
        out = run_expiry_reminders_job()
        summary = out.get('summary_text') or ''
        self.assertNotIn('Hidden Due Member', summary)
        self.assertNotIn('hidden.due@example.com', summary)
        self.assertIn('Due Email Member', summary)
        digest_mail = ' '.join(
            str(call.kwargs.get('message') or (call.args[1] if len(call.args) > 1 else ''))
            for call in mock_client_mail.call_args_list
        )
        self.assertNotIn('Hidden Due Member', digest_mail)
        self.assertNotIn('hidden.due@example.com', digest_mail)
        digest = MemberNotifyLog.objects.filter(
            channel='owner_email', kind='due', member__isnull=True, status='sent',
        ).latest('id')
        self.assertNotIn('Hidden Due Member', digest.detail or '')
        self.assertNotIn('hidden.due@example.com', digest.detail or '')

    @patch(
        'members.utils.expiry_reminders.run_due_sms',
        return_value={'sent': 0, 'skipped': 0, 'failed': 0},
    )
    @patch('members.utils.expiry_reminders.send_member_notify_email', return_value=True)
    def test_due_member_email_sends_when_allow_email_off(self, mock_email, _due):
        profile = GymProfileSettings.load()
        profile.allow_email = False
        profile.allow_owner_email = False
        profile.notify_membership_expiry = False
        profile.save()

        out = run_expiry_reminders_job()
        self.assertEqual(out['sms_birthday']['reason'], 'birthday_runs_on_own_cron')
        self.assertFalse(out['member_email']['skipped'])
        self.assertEqual(out['member_email']['sent'], 1)
        self.assertTrue(out['owner_digest']['skipped'])
        mock_email.assert_called()

        self.assertTrue(
            MemberNotifyLog.objects.filter(
                member=self.member,
                channel='email',
                kind='due',
                status='sent',
                ref_key__startswith='due-email:',
            ).exists()
        )
        self.assertTrue(
            MemberNotifyLog.objects.filter(
                channel='owner_email',
                kind='due',
                status='skipped',
                ref_key__startswith='owner-digest:',
            ).exists()
        )

        out2 = run_expiry_reminders_job()
        self.assertEqual(out2['member_email']['sent'], 0)
        self.assertEqual(mock_email.call_count, 1)
