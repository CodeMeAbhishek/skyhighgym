"""Email Report rows, gym Gmail copies, bounce alerts, and OTP-gated export."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    GymProfileSettings,
    Member,
    MemberMembership,
    MemberNotifyLog,
    MemberPlan,
    MembershipPackage,
    PaymentHistory,
)
from members.utils.member_notify import notify_after_sale
from members.utils.report_queries import email_send_log_rows

User = get_user_model()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    CLIENT_EMAIL_HOST_USER='gym.inbox@example.com',
    CLIENT_API_FROM_EMAIL='noreply@skyhighgym.fitness',
    STAFF_EMAIL='gym.inbox@example.com',
    ADMIN_EMAIL='gym.inbox@example.com',
    RESEND_API_KEY='',
)
class EmailReportTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            'email_rpt_owner', 'email.rpt.owner@example.com', 'pass'
        )
        self.staff = User.objects.create_user(
            'email_rpt_staff', 'email.rpt.staff@example.com', 'pass', is_staff=True
        )
        self.client = Client()
        self.today = timezone.localdate()
        self.profile = GymProfileSettings.load()
        self.profile.allow_email = True
        self.profile.allow_sms = False
        self.profile.allow_owner_email = True
        self.profile.notify_new_member = True
        self.profile.notify_payment_received = True
        self.profile.notify_membership_expiry = True
        self.profile.save()
        self.member = Member.objects.create(
            name='Email Report Member',
            phone='+919900003333',
            email='email.report.member@example.com',
            reg_no='ER-1',
        )
        self.hidden = Member.objects.create(
            name='Hidden Email Member',
            phone='+919900003334',
            email='hidden.email@example.com',
            reg_no='ER-H',
            is_hidden=True,
        )
        self.package = MembershipPackage.objects.create(
            name='Email Report Pack',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            category=MembershipPackage.CATEGORY_GENERAL,
            program_type='GP',
            is_active=True,
        )
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.package,
            membership_type='Gym',
            plan='Monthly',
            program_type='GP',
            start_date=self.today,
            end_date=self.today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=self.today,
            amount=Decimal('1000'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
        )

    def test_sale_owner_alert_logs_without_gym_gmail(self):
        mail.outbox.clear()
        with patch('members.utils.member_sms.send_sms') as mock_sms:
            mock_sms.return_value = type('R', (), {'ok': False, 'skipped': True, 'reason': 'sms_gate_off'})()
            notify_after_sale(
                self.member,
                kind='renew',
                membership=self.membership,
                payment=self.payment,
            )
        gym_copies = [
            msg for msg in mail.outbox
            if 'gym.inbox@example.com' in list(msg.to) + list(msg.cc or [])
        ]
        self.assertEqual(gym_copies, [])
        row = MemberNotifyLog.objects.filter(
            member=self.member, channel='owner_email', kind='renew', status='sent'
        ).first()
        self.assertIsNotNone(row)
        self.assertTrue(row.subject)

    def test_invoice_email_has_no_gym_cc_and_is_logged(self):
        self.client.force_login(self.owner)
        mail.outbox.clear()
        with patch('members.utils.invoice_pdf.invoice_html_to_pdf', return_value=b'%PDF-1.4 fake'), patch(
            'members.utils.invoice_pdf.member_rules_pdf_bytes', return_value=b''
        ):
            resp = self.client.get(
                reverse('members:send_invoice_email', args=[self.member.pk, self.payment.pk])
            )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, [self.member.email])
        self.assertEqual(list(msg.cc or []), [])
        row = MemberNotifyLog.objects.filter(
            member=self.member, channel='email', kind='invoice', status='sent'
        ).first()
        self.assertIsNotNone(row)
        self.assertIn('Invoice', row.subject)

    def test_plan_email_has_no_gym_cc_and_is_logged(self):
        plan = MemberPlan.objects.create(
            member=self.member,
            kind=MemberPlan.KIND_DIET,
            plan_json={'summary': 'Eat well'},
            calories=1800,
            protein_g=120,
            carbs_g=180,
            fat_g=50,
        )
        self.client.force_login(self.owner)
        mail.outbox.clear()
        with patch('members.views._render_plan_pdf_bytes', return_value=b'%PDF-1.4 plan'):
            resp = self.client.post(
                reverse('members:member_plan_email', args=[self.member.pk, plan.pk])
            )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, [self.member.email])
        self.assertEqual(list(msg.cc or []), [])
        self.assertTrue(
            MemberNotifyLog.objects.filter(
                member=self.member, channel='email', kind='plan', status='sent'
            ).exists()
        )

    def test_bulk_email_is_logged(self):
        self.client.force_login(self.owner)
        resp = self.client.post(
            reverse('members:bulk_bcc_email'),
            {
                'subject': 'Holiday hours',
                'body': 'Gym closed on Sunday.',
                'confirm': '1',
                'audience_qs': '',
                'page_type': '',
            },
        )
        self.assertEqual(resp.status_code, 302)
        row = MemberNotifyLog.objects.filter(channel='email', kind='bulk', status='sent').first()
        self.assertIsNotNone(row)
        self.assertEqual(row.subject, 'Holiday hours')

    def test_bounce_still_mails_gym_and_appears_on_report(self):
        mail.outbox.clear()
        event = {
            'type': 'email.bounced',
            'data': {
                'to': [self.member.email],
                'subject': 'Welcome to Sky High Gym',
                'tags': {'member_id': str(self.member.pk), 'type': 'member_notify'},
                'bounce': {'message': 'Mailbox does not exist', 'type': 'hard'},
            },
        }
        with patch('members.resend_webhooks._verify_resend_payload', return_value=event):
            resp = self.client.post(
                reverse('resend_webhook'),
                data=b'{}',
                content_type='application/json',
            )
        self.assertEqual(resp.status_code, 204)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['gym.inbox@example.com'])
        row = MemberNotifyLog.objects.filter(kind='bounce', status='failed').first()
        self.assertIsNotNone(row)
        self.assertEqual(row.member_id, self.member.pk)
        self.assertIn('Mailbox does not exist', row.detail)

    def test_hidden_member_omitted_from_rows(self):
        MemberNotifyLog.objects.create(
            member=self.member,
            channel='email',
            kind='birthday',
            status='sent',
            recipient=self.member.email,
            subject='Happy Birthday',
        )
        MemberNotifyLog.objects.create(
            member=self.hidden,
            channel='email',
            kind='birthday',
            status='sent',
            recipient=self.hidden.email,
            subject='Happy Birthday hidden',
        )
        rows = email_send_log_rows(date_from=self.today, date_to=self.today)
        names = {r['member'].name for r in rows if r.get('member')}
        self.assertIn('Email Report Member', names)
        self.assertNotIn('Hidden Email Member', names)

    def test_owner_can_view_report_staff_without_permission_cannot(self):
        MemberNotifyLog.objects.create(
            member=self.member,
            channel='email',
            kind='due',
            status='skipped',
            recipient='',
            subject='',
            detail='no_valid_email',
        )
        self.client.force_login(self.owner)
        resp = self.client.get(
            reverse('members:report_emails'),
            {'from': self.today.isoformat(), 'to': self.today.isoformat()},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Email Report')
        self.assertContains(resp, 'Email Report Member')
        self.assertContains(resp, 'no_valid_email')

        self.client.force_login(self.staff)
        denied = self.client.get(reverse('members:report_emails'))
        self.assertEqual(denied.status_code, 403)

    def test_staff_with_payment_view_can_open_but_cannot_export(self):
        from members.models import Role, UserRole

        role = Role.objects.create(
            name='Email Report Desk',
            permissions={'PaymentHistory': {'view': True}},
        )
        UserRole.objects.create(user=self.staff, role=role, is_active=True)
        self.client.force_login(self.staff)
        resp = self.client.get(reverse('members:report_emails'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Email Report')
        self.assertNotContains(resp, 'format=csv')
        denied = self.client.get(
            reverse('members:report_emails'),
            {'format': 'csv'},
        )
        self.assertEqual(denied.status_code, 403)

    def test_export_requires_owner_otp(self):
        self.client.force_login(self.owner)
        resp = self.client.get(
            reverse('members:report_emails'),
            {
                'from': self.today.isoformat(),
                'to': self.today.isoformat(),
                'format': 'csv',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/members/reports/export-otp/', resp.url)

        self.client.force_login(self.staff)
        denied = self.client.get(
            reverse('members:report_emails'),
            {'format': 'csv'},
        )
        self.assertEqual(denied.status_code, 403)
