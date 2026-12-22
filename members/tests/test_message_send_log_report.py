"""Messages sent report includes successful TextBee SMS (MemberSmsLog)."""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import Member, MemberSmsLog, WhatsAppBirthdayLog
from members.utils.member_sms import KIND_DUE, KIND_NEW
from members.utils.report_queries import message_send_log_rows
from members.utils.textbee import TextBeeResult


class MessageSendLogRowsTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            name='SMS Report Test',
            phone='+919988776655',
            reg_no='SMS-RPT-1',
        )
        self.now = timezone.now()
        self.day = self.now.date()

    def test_successful_sms_appears_in_rows(self):
        body = (
            'Dear SMS Report Test, Your Gym for 1 Month will be due on 14-12-2026. '
            'Connect with gym front desk for renewal. Ignore if done.'
        )
        MemberSmsLog.objects.create(
            member=self.member,
            kind=KIND_DUE,
            ref_key=f'due:{self.member.pk}:{self.day.isoformat()}',
            phone='+919988776655',
            message=body,
            batch_id='tb-batch-1',
        )
        rows = message_send_log_rows(date_from=self.day, date_to=self.day)
        sms_rows = [r for r in rows if r['channel'] == 'SMS']
        self.assertEqual(len(sms_rows), 1)
        self.assertEqual(sms_rows[0]['kind'], 'Membership due reminder')
        self.assertEqual(sms_rows[0]['message'], body)
        self.assertEqual(sms_rows[0]['message_id'], 'tb-batch-1')
        self.assertEqual(sms_rows[0]['status'], 'Delivered')
        self.assertEqual(sms_rows[0]['member'].pk, self.member.pk)

    def test_reconstructs_message_when_body_missing(self):
        from datetime import timedelta
        from decimal import Decimal

        from members.models import MemberMembership, PaymentHistory

        membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='1 Month',
            start_date=self.day,
            end_date=self.day + timedelta(days=30),
            status='Active',
        )
        payment = PaymentHistory.objects.create(
            member=self.member,
            period=membership,
            amount=Decimal('3000.00'),
            payment_date=self.day,
            payment_method='UPI',
            payment_type='GYM',
        )
        MemberSmsLog.objects.create(
            member=self.member,
            kind=KIND_NEW,
            ref_key=str(payment.pk),
            phone='+919988776655',
            message='',
            batch_id='',
        )
        rows = message_send_log_rows(date_from=self.day, date_to=self.day, kind='new')
        self.assertEqual(len(rows), 1)
        self.assertIn('payment of Rs.', rows[0]['message'])
        self.assertIn('3000', rows[0]['message'])
        self.assertEqual(rows[0]['status'], 'Delivered')
        self.assertTrue(
            MemberSmsLog.objects.get(member=self.member, kind=KIND_NEW, ref_key=str(payment.pk)).message
        )

    def test_kind_sms_excludes_whatsapp(self):
        MemberSmsLog.objects.create(
            member=self.member,
            kind=KIND_NEW,
            ref_key='pay:1',
            phone='+919988776655',
            batch_id='tb-new',
        )
        WhatsAppBirthdayLog.objects.create(
            member=self.member,
            year=self.day.year,
            message_id='wa-bday',
        )
        rows = message_send_log_rows(date_from=self.day, date_to=self.day, kind='sms')
        self.assertTrue(rows)
        self.assertTrue(all(r['channel'] == 'SMS' for r in rows))

    def test_kind_due_filters_sms_kind(self):
        MemberSmsLog.objects.create(
            member=self.member,
            kind=KIND_DUE,
            ref_key='due:1',
            phone='+919988776655',
        )
        MemberSmsLog.objects.create(
            member=self.member,
            kind=KIND_NEW,
            ref_key='pay:2',
            phone='+919988776655',
        )
        rows = message_send_log_rows(date_from=self.day, date_to=self.day, kind='due')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['kind'], 'Membership due reminder')


@override_settings(
    TEXTBEE_API_KEY='test-key',
    TEXTBEE_DEVICE_ID='dev-1',
    SMS_LIVE=True,
)
class MessageSendLogReportViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser(
            'smsreport', 'smsreport@example.com', 'pass'
        )
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            name='Report UI Member',
            phone='+919900112233',
            reg_no='SMS-UI-1',
        )

    def test_report_lists_sms_after_successful_send(self):
        body = (
            'Dear Report UI Member, Your Gym for 1 Month will be due on 14-12-2026. '
            'Connect with gym front desk for renewal. Ignore if done.'
        )
        MemberSmsLog.objects.create(
            member=self.member,
            kind=KIND_DUE,
            ref_key='due:ui',
            phone='+919900112233',
            message=body,
            batch_id='batch-ui',
        )
        today = timezone.localdate()
        url = reverse('members:report_messages')
        resp = self.client.get(url, {'from': today.isoformat(), 'to': today.isoformat()})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'SMS Report')
        self.assertContains(resp, 'Report UI Member')
        self.assertContains(resp, 'Connect with gym front desk for renewal')
        self.assertContains(resp, 'Delivered')

    def test_report_message_urls_are_clickable_links(self):
        invoice_url = (
            'https://invoice.skyhighgym.fitness/i/5VwVLeIy5nsklrJZgsX4JFDZjz2FfmwdGjz58y2YPx4/'
        )
        body = (
            'Dear Report UI Member, payment of Rs. 1500(Renew). '
            f'Invoice: {invoice_url}'
        )
        MemberSmsLog.objects.create(
            member=self.member,
            kind=KIND_NEW,
            ref_key='pay:link',
            phone='+919900112233',
            message=body,
            batch_id='batch-link',
        )
        today = timezone.localdate()
        resp = self.client.get(
            reverse('members:report_messages'),
            {'from': today.isoformat(), 'to': today.isoformat()},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f'href="{invoice_url}"')
        self.assertContains(resp, 'target="_blank"')
        self.assertContains(resp, 'rel="noopener noreferrer"')

    @patch('members.utils.member_sms.send_sms')
    def test_send_member_sms_then_visible_on_report(self, mock_send):
        from members.models import GymProfileSettings
        from members.utils.member_sms import send_member_sms

        mock_send.return_value = TextBeeResult(ok=True, batch_id='live-batch')
        settings_obj = GymProfileSettings.load()
        settings_obj.allow_sms = True
        settings_obj.notify_membership_expiry = True
        settings_obj.save()

        result = send_member_sms(
            self.member,
            KIND_DUE,
            context={
                'NAME': self.member.name,
                'PLAN': 'Gym',
                'DURATION': '1 Month',
                'DUE_DATE': '14-12-2026',
            },
            ref_key='due:flow-1',
        )
        self.assertTrue(result.ok)
        self.assertTrue(
            MemberSmsLog.objects.filter(
                member=self.member, kind=KIND_DUE, ref_key='due:flow-1'
            ).exists()
        )
        today = timezone.localdate()
        resp = self.client.get(
            reverse('members:report_messages'),
            {'from': today.isoformat(), 'to': today.isoformat(), 'kind': 'sms'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Report UI Member')
        self.assertContains(resp, 'will be due on')
        log = MemberSmsLog.objects.get(member=self.member, kind=KIND_DUE, ref_key='due:flow-1')
        self.assertIn('will be due on', log.message)
