"""Professional member notify emails: HTML copy, invoice PDF on sales, no gym CC."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from members.models import (
    GymProfileSettings,
    Member,
    MemberMembership,
    MemberNotifyLog,
    MembershipPackage,
    PaymentHistory,
)
from members.utils.member_email import (
    KIND_BIRTHDAY,
    KIND_DUE,
    KIND_NEW,
    KIND_THANK_YOU,
    build_member_notify_context,
    send_member_notify_email,
)
from members.utils.member_notify import notify_after_sale, schedule_notify_after_sale


@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    CLIENT_EMAIL_HOST_USER='gym.inbox@example.com',
    CLIENT_API_FROM_EMAIL='noreply@skyhighgym.fitness',
    RESEND_API_KEY='',
)
class MemberNotifyEmailTests(TestCase):
    def setUp(self):
        self.profile = GymProfileSettings.load()
        self.profile.allow_email = True
        self.profile.allow_sms = False
        self.profile.allow_owner_email = False
        self.profile.notify_new_member = True
        self.profile.notify_payment_received = True
        self.profile.notify_membership_expiry = True
        self.profile.name = 'Skyhigh Gym and Fitness'
        self.profile.contact = '9876543210'
        self.profile.save()

        self.member = Member.objects.create(
            name='Nayan Test',
            phone='+919900001111',
            reg_no='EM-1',
            email='nayan@example.com',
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
        )

    def test_build_context_welcome_and_due(self):
        ctx = {
            'NAME': 'Nayan',
            'AMOUNT': '1000',
            'PLAN': 'Gold',
            'DURATION': '1 months',
            'START': '01-03-2026',
            'END': '31-03-2026',
            'DUE_DATE': '31-03-2026',
        }
        welcome = build_member_notify_context(KIND_NEW, ctx, invoice_attached=True)
        self.assertIn('Welcome', welcome['subject_title'])
        self.assertTrue(welcome['show_payment_box'])
        self.assertTrue(welcome['invoice_attached'])

        due = build_member_notify_context(KIND_DUE, ctx)
        self.assertIn('due', due['subject_title'].lower())
        self.assertTrue(due['show_due_box'])
        self.assertFalse(due['show_payment_box'])

    def test_send_has_html_and_no_gym_cc(self):
        ok = send_member_notify_email(
            self.member,
            KIND_BIRTHDAY,
            context={'NAME': self.member.name},
        )
        self.assertTrue(ok)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, ['nayan@example.com'])
        self.assertEqual(list(msg.cc or []), [])
        self.assertNotIn('gym.inbox@example.com', msg.to)
        self.assertIn('Happy Birthday', msg.subject)
        self.assertTrue(msg.alternatives)
        self.assertEqual(msg.alternatives[0][1], 'text/html')

    @patch('members.utils.member_email._invoice_pdf_attachment')
    def test_sale_email_attaches_invoice_pdf(self, mock_pdf):
        mock_pdf.return_value = ('Invoice_EM-1_001.pdf', b'%PDF-1.4 fake', 'application/pdf')
        ok = send_member_notify_email(
            self.member,
            KIND_NEW,
            payment=self.payment,
            membership=self.membership,
        )
        self.assertTrue(ok)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertIn('Welcome', msg.subject)
        self.assertEqual(len(msg.attachments), 1)
        self.assertEqual(msg.attachments[0][0], 'Invoice_EM-1_001.pdf')
        self.assertIn('invoice is attached', msg.body.lower())
        mock_pdf.assert_called_once_with(self.payment)

    def test_thank_you_has_no_invoice(self):
        ok = send_member_notify_email(
            self.member,
            KIND_THANK_YOU,
            membership=self.membership,
        )
        self.assertTrue(ok)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].attachments, [])

    def test_skips_when_no_member_email(self):
        self.member.email = ''
        self.member.save(update_fields=['email'])
        self.assertFalse(
            send_member_notify_email(
                self.member,
                KIND_DUE,
                membership=self.membership,
            )
        )
        self.assertEqual(len(mail.outbox), 0)

    @patch('members.utils.member_sms.send_sms')
    @patch('members.utils.member_email._invoice_pdf_attachment')
    def test_notify_after_sale_uses_professional_email(self, mock_pdf, mock_sms):
        mock_pdf.return_value = None
        mock_sms.return_value = MagicMock(ok=False, skipped=True, reason='sms_gate_off')
        out = notify_after_sale(
            self.member,
            kind='new',
            membership=self.membership,
            payment=self.payment,
        )
        self.assertTrue(out['email'])
        self.assertTrue(out['thank_you_email'])
        subjects = {m.subject for m in mail.outbox}
        self.assertTrue(any('Welcome' in s for s in subjects))
        self.assertTrue(any('Thank you' in s for s in subjects))
        for msg in mail.outbox:
            self.assertEqual(list(msg.cc or []), [])
            self.assertNotIn('gym.inbox@example.com', msg.to)
        self.assertTrue(
            MemberNotifyLog.objects.filter(
                member=self.member, channel='email', kind='new', status='sent'
            ).exists()
        )

    @patch('members.utils.member_sms.send_sms')
    @patch('members.utils.member_email.send_member_notify_email')
    def test_schedule_runs_sync_under_tests(self, mock_email, mock_sms):
        mock_email.return_value = True
        mock_sms.return_value = MagicMock(ok=False, skipped=True, reason='sms_gate_off')
        out = schedule_notify_after_sale(
            self.member,
            kind='renew',
            membership=self.membership,
            payment=self.payment,
        )
        self.assertTrue(out['email'])
        self.assertNotIn('queued', out)
        mock_email.assert_called()
        self.assertFalse(
            MemberNotifyLog.objects.filter(
                member=self.member, kind='sale_job', status='queued'
            ).exists()
        )

    @patch('members.utils.member_sms.send_sms')
    @patch(
        'members.utils.member_email.send_member_notify_email',
        side_effect=RuntimeError('Resend domain not verified'),
    )
    def test_email_failure_is_logged(self, mock_email, mock_sms):
        mock_sms.return_value = MagicMock(ok=True, skipped=False, batch_id='b1')
        out = notify_after_sale(
            self.member,
            kind='upgrade',
            membership=self.membership,
            payment=self.payment,
        )
        self.assertFalse(out['email'])
        row = MemberNotifyLog.objects.filter(
            member=self.member, channel='email', kind='upgrade', status='failed'
        ).first()
        self.assertIsNotNone(row)
        self.assertIn('domain not verified', row.detail)
