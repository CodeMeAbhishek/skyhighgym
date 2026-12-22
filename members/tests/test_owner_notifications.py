"""Owner/developer mobile notification inbox: login, OTP, SMS logs; no Gmail."""

import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.models import (
    AuditLog,
    Employee,
    GymProfileSettings,
    Member,
    MemberMembership,
    MemberSmsLog,
    MembershipPackage,
    MobileStaffToken,
    OwnerEventLog,
    OwnerNotification,
    PaymentHistory,
    Role,
    UserRole,
)
from members.signals import send_login_logout_notification_email
from members.utils.member_notify import run_birthday_sms, run_due_sms
from members.utils.member_sms import KIND_NEW, send_member_sms
from members.utils.owner_notifications import (
    PURPOSE_COUPON,
    PURPOSE_EXCEL,
    PURPOSE_PROFILE,
    PURPOSE_REPORT,
)
from members.utils.textbee import TextBeeResult

User = get_user_model()


@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    SMS_LIVE=False,
    TEXTBEE_API_KEY='test-key',
    TEXTBEE_DEVICE_ID='dev-1',
    SMS_TEST_PHONES='9900001111',
    WHATSAPP_ENABLED=False,
    DEVELOPER_EMAIL='notify_dev@example.com',
)
class OwnerNotificationTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))
        mail.outbox.clear()

        self.owner = User.objects.create_superuser(
            'notify_owner', 'notify_owner@example.com', 'ownerpass'
        )
        UserRole.objects.get_or_create(
            user=self.owner,
            role=Role.objects.get(name='Gym Owner'),
            defaults={'is_active': True},
        )
        self.developer = User.objects.create_superuser(
            'notify_dev', 'notify_dev@example.com', 'devpass'
        )
        self.staff = User.objects.create_user(
            username='notify_staff',
            email='notify_staff@example.com',
            password='9876543210',
            is_staff=True,
        )
        emp = Employee.objects.create(
            name='Notify Staff',
            phone='+919876543210',
            email='notify_staff@example.com',
            job_roles=[Employee.JOB_FRONT_DESK],
            is_active=True,
            user=self.staff,
        )
        assign_role_for_employee(emp)

        self.profile = GymProfileSettings.load()
        self.profile.allow_owner_login_email = True
        self.profile.allow_sms = True
        self.profile.notify_new_member = True
        self.profile.notify_payment_received = True
        self.profile.notify_membership_expiry = True
        self.profile.save()

        today = timezone.localdate()
        self.member = Member.objects.create(
            name='Notify Member',
            phone='+919900001111',
            reg_no='NTF-001',
            email='member@example.com',
        )
        self.package = MembershipPackage.objects.create(
            name='Notify Monthly',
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

    def _token(self, user):
        return MobileStaffToken.issue_for_user(user).key

    def _api(self, method, name, token, data=None, **query):
        headers = {'HTTP_AUTHORIZATION': f'Bearer {token}'} if token else {}
        url = reverse(f'mobile_api:{name}')
        if method == 'get':
            return self.client.get(url, query, **headers)
        if data is None:
            return self.client.post(url, **headers)
        return self.client.post(
            url, json.dumps(data), content_type='application/json', **headers
        )

    def test_staff_and_anonymous_get_404(self):
        for tok in (None, 'bogus', self._token(self.staff)):
            self.assertEqual(self._api('get', 'notifications', tok).status_code, 404)
            self.assertEqual(self._api('get', 'notifications_unread_count', tok).status_code, 404)
            self.assertEqual(self._api('post', 'notifications_read_all', tok).status_code, 404)

    def test_me_flag_owner_developer_staff(self):
        for user, expected in (
            (self.owner, True),
            (self.developer, True),
            (self.staff, False),
        ):
            resp = self.client.get(
                reverse('mobile_api:me'),
                HTTP_AUTHORIZATION=f'Bearer {self._token(user)}',
            )
            self.assertEqual(resp.json()['user']['can_view_notifications'], expected)

    def test_login_always_logged_and_mail_never_sent(self):
        mail.outbox.clear()
        self.profile.allow_owner_login_email = False
        self.profile.save(update_fields=['allow_owner_login_email'])
        send_login_logout_notification_email(self.staff, 'LOGIN', request=None)
        self.assertTrue(
            OwnerEventLog.objects.filter(kind='login', event='login', actor=self.staff).exists()
        )
        self.assertFalse(
            OwnerNotification.objects.filter(recipient=self.owner, event__kind='login').exists()
        )
        self.assertEqual(len(mail.outbox), 0)

        self.profile.allow_owner_login_email = True
        self.profile.save(update_fields=['allow_owner_login_email'])
        send_login_logout_notification_email(self.staff, 'LOGIN', request=None)
        self.assertTrue(
            OwnerNotification.objects.filter(recipient=self.owner, event__kind='login').exists()
        )
        self.assertTrue(
            OwnerNotification.objects.filter(recipient=self.developer, event__kind='login').exists()
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_developer_login_does_not_alert(self):
        send_login_logout_notification_email(self.developer, 'LOGIN', request=None)
        self.assertTrue(
            OwnerEventLog.objects.filter(kind='login', actor=self.developer).exists()
        )
        self.assertFalse(
            OwnerNotification.objects.filter(event__actor=self.developer, event__kind='login').exists()
        )

    def test_mobile_login_writes_audit_and_event(self):
        mail.outbox.clear()
        resp = self.client.post(
            reverse('mobile_api:login'),
            data=json.dumps({'email': 'notify_staff@example.com', 'password': '9876543210'}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertTrue(
            AuditLog.objects.filter(action='LOGIN', changed_by=self.staff).exists()
        )
        self.assertTrue(
            OwnerEventLog.objects.filter(
                kind='login', event='login', actor=self.staff, surface='mobile'
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_excel_otp_goes_to_inbox_not_email(self):
        mail.outbox.clear()
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('members:download_excel'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'notification bell')
        otp = self.client.session.get('excel_otp')
        self.assertEqual(len(str(otp)), 6)
        issued = OwnerEventLog.objects.filter(
            kind='otp', event='otp_issued', otp_purpose=PURPOSE_EXCEL
        ).latest('created_at')
        self.assertEqual(issued.otp_code, str(otp))
        self.assertTrue(issued.otp_is_live())
        self.assertEqual(len(mail.outbox), 0)

        listed = self._api('get', 'notifications', self._token(self.owner), kind='otp')
        self.assertEqual(listed.status_code, 200)
        codes = [row['otp_code'] for row in listed.json()['results'] if row['otp_live']]
        self.assertIn(str(otp), codes)

        bad = self.client.post(reverse('members:verify_otp_and_download_excel'), {'otp': '000000'})
        self.assertEqual(bad.status_code, 200)
        self.assertTrue(
            OwnerEventLog.objects.filter(event='otp_failed', otp_purpose=PURPOSE_EXCEL).exists()
        )

        good = self.client.post(
            reverse('members:verify_otp_and_download_excel'), {'otp': str(otp)}
        )
        self.assertEqual(good.status_code, 302)
        issued.refresh_from_db()
        self.assertFalse(issued.otp_is_live())
        listed = self._api('get', 'notifications', self._token(self.owner), kind='otp')
        live_codes = [row['otp_code'] for row in listed.json()['results'] if row.get('otp_code')]
        self.assertNotIn(str(otp), live_codes)

    def test_report_otp_not_emailed(self):
        mail.outbox.clear()
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('members:report_export_request_otp'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'notification bell')
        self.assertTrue(
            OwnerEventLog.objects.filter(otp_purpose=PURPOSE_REPORT, event='otp_issued').exists()
        )
        self.assertEqual(len(mail.outbox), 0)

    @patch('members.utils.member_sms.send_sms')
    def test_sms_sent_skipped_failed_logged(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b-ok')
        sent = send_member_sms(
            self.member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key=str(self.payment.pk),
        )
        self.assertTrue(sent.ok)
        self.assertTrue(MemberSmsLog.objects.filter(member=self.member, kind=KIND_NEW).exists())
        self.assertTrue(
            OwnerEventLog.objects.filter(event='sms_sent', member=self.member).exists()
        )

        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        skipped = send_member_sms(
            self.member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key='skip-1',
        )
        self.assertTrue(skipped.skipped)
        self.assertTrue(
            OwnerEventLog.objects.filter(
                event='sms_skipped', member=self.member, detail__icontains='sms_gate_off'
            ).exists()
        )

        self.profile.allow_sms = True
        self.profile.save(update_fields=['allow_sms'])
        mock_send.return_value = TextBeeResult(ok=False, message='gateway down')
        failed = send_member_sms(
            self.member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key='fail-1',
        )
        self.assertFalse(failed.ok)
        self.assertTrue(
            OwnerEventLog.objects.filter(event='sms_failed', member=self.member).exists()
        )

        listed = self._api('get', 'notifications', self._token(self.owner), kind='sms')
        events = {row['event'] for row in listed.json()['results']}
        self.assertIn('sms_sent', events)
        self.assertIn('sms_skipped', events)
        self.assertIn('sms_failed', events)

    @patch('members.utils.member_sms.send_sms')
    def test_sms_notification_uses_exact_sms_report_message(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b-exact')
        sent = send_member_sms(
            self.member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key=str(self.payment.pk),
        )
        self.assertTrue(sent.ok)
        log = MemberSmsLog.objects.get(member=self.member, kind=KIND_NEW)
        from members.utils.member_sms import message_body_for_sms_log

        exact = message_body_for_sms_log(log)
        self.assertTrue(exact.startswith('Dear Notify Member'))
        listed = self._api('get', 'notifications', self._token(self.owner), kind='sms')
        sent_rows = [row for row in listed.json()['results'] if row['event'] == 'sms_sent']
        self.assertEqual(len(sent_rows), 1)
        self.assertEqual(sent_rows[0]['message'], exact)
        self.assertEqual(sent_rows[0]['detail'], exact)
        self.assertNotEqual(sent_rows[0]['detail'], 'New membership payment · ******1111')

    def test_old_brief_sms_notification_resolves_report_message(self):
        body = (
            'Dear Notify Member, Happy Birthday from Sky High Gym and Fitness! '
            'Wishing you a strong year ahead.'
        )
        log = MemberSmsLog.objects.create(
            member=self.member,
            kind='birthday',
            ref_key=f'bday:{self.member.pk}:2026',
            phone=self.member.phone,
            message=body,
            batch_id='old-bday',
        )
        event = OwnerEventLog.objects.create(
            kind=OwnerEventLog.KIND_SMS,
            event=OwnerEventLog.EVENT_SMS_SENT,
            status=OwnerEventLog.STATUS_SENT,
            title=f'SMS delivered: {self.member.name}',
            detail='Birthday wish · ******1111 · old-bday',
            member=self.member,
            source_key=f'sms:{self.member.pk}:birthday:{log.ref_key}',
        )
        OwnerNotification.objects.create(recipient=self.owner, event=event)
        listed = self._api('get', 'notifications', self._token(self.owner), kind='sms')
        match = [item for item in listed.json()['results'] if item['title'] == f'SMS delivered: {self.member.name}']
        self.assertTrue(match)
        self.assertEqual(match[0]['message'], body)
        self.assertEqual(match[0]['detail'], body)

    def test_hidden_member_sms_not_in_inbox(self):
        hidden = Member.all_objects.create(
            name='Hidden SMS',
            phone='+919900002222',
            reg_no='NTF-HID',
            is_hidden=True,
        )
        with patch('members.utils.member_sms.send_sms') as mock_send:
            mock_send.return_value = TextBeeResult(ok=True, batch_id='hid')
            send_member_sms(hidden, KIND_NEW, ref_key='hid-1')
        self.assertTrue(OwnerEventLog.objects.filter(member=hidden, kind='sms').exists())
        listed = self._api('get', 'notifications', self._token(self.owner), kind='sms')
        titles = [row['title'] for row in listed.json()['results']]
        self.assertFalse(any('Hidden SMS' in title for title in titles))

    @patch('members.utils.member_sms.send_sms')
    def test_due_skip_writes_notify_and_owner_log(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='due')
        self.member.phone = ''
        self.member.save(update_fields=['phone'])
        today = timezone.localdate()
        self.membership.end_date = today + timedelta(days=7)
        self.membership.save(update_fields=['end_date'])
        result = run_due_sms(days_before=7)
        self.assertGreaterEqual(result['skipped'], 1)
        self.assertTrue(
            OwnerEventLog.objects.filter(event='sms_skipped', member=self.member).exists()
        )

    def test_mark_read_scoped_to_recipient(self):
        send_login_logout_notification_email(self.staff, 'LOGIN', request=None)
        owner_row = OwnerNotification.objects.filter(recipient=self.owner).latest('id')
        other = self.client.post(
            reverse('mobile_api:notifications_mark_read', kwargs={'pk': owner_row.pk}),
            HTTP_AUTHORIZATION=f'Bearer {self._token(self.developer)}',
        )
        self.assertEqual(other.status_code, 404)
        ok = self.client.post(
            reverse('mobile_api:notifications_mark_read', kwargs={'pk': owner_row.pk}),
            HTTP_AUTHORIZATION=f'Bearer {self._token(self.owner)}',
        )
        self.assertEqual(ok.status_code, 200)
        owner_row.refresh_from_db()
        self.assertIsNotNone(owner_row.read_at)

        unread = self.client.post(
            reverse('mobile_api:notifications_mark_unread', kwargs={'pk': owner_row.pk}),
            HTTP_AUTHORIZATION=f'Bearer {self._token(self.owner)}',
        )
        self.assertEqual(unread.status_code, 200)
        owner_row.refresh_from_db()
        self.assertIsNone(owner_row.read_at)
        other_unread = self.client.post(
            reverse('mobile_api:notifications_mark_unread', kwargs={'pk': owner_row.pk}),
            HTTP_AUTHORIZATION=f'Bearer {self._token(self.developer)}',
        )
        self.assertEqual(other_unread.status_code, 404)

    def test_web_login_and_logout_write_event_log(self):
        mail.outbox.clear()
        login = self.client.post(
            reverse('custom_login'),
            {'username': 'notify_staff@example.com', 'password': '9876543210'},
        )
        self.assertEqual(login.status_code, 302)
        self.assertTrue(
            OwnerEventLog.objects.filter(
                kind='login', event='login', actor=self.staff, surface='web'
            ).exists()
        )
        self.client.get(reverse('logout'))
        self.assertTrue(
            OwnerEventLog.objects.filter(
                kind='login', event='logout', actor=self.staff, surface='web'
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_mobile_logout_writes_audit_and_event(self):
        mail.outbox.clear()
        login = self.client.post(
            reverse('mobile_api:login'),
            data=json.dumps({'email': 'notify_staff@example.com', 'password': '9876543210'}),
            content_type='application/json',
        )
        self.assertEqual(login.status_code, 200, login.content)
        token = login.json()['token']
        logout = self._api('post', 'logout', token)
        self.assertEqual(logout.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action='LOGOUT', changed_by=self.staff).exists())
        self.assertTrue(
            OwnerEventLog.objects.filter(
                kind='login', event='logout', actor=self.staff, surface='mobile'
            ).exists()
        )
        self.assertEqual(len(mail.outbox), 0)

    def test_developer_can_list_notifications(self):
        send_login_logout_notification_email(self.staff, 'LOGIN', request=None)
        listed = self._api('get', 'notifications', self._token(self.developer), kind='login')
        self.assertEqual(listed.status_code, 200)
        self.assertGreaterEqual(listed.json()['total'], 1)

    def test_excel_otp_expired_is_logged_and_masked(self):
        mail.outbox.clear()
        self.client.force_login(self.owner)
        self.client.get(reverse('members:download_excel'))
        otp = self.client.session.get('excel_otp')
        session = self.client.session
        session['excel_otp_time'] = (timezone.now() - timedelta(minutes=10)).isoformat()
        session.save()
        resp = self.client.post(reverse('members:verify_otp_and_download_excel'), {'otp': str(otp)})
        self.assertIn(resp.status_code, (200, 302))
        self.assertTrue(
            OwnerEventLog.objects.filter(event='otp_expired', otp_purpose=PURPOSE_EXCEL).exists()
        )
        listed = self._api('get', 'notifications', self._token(self.owner), kind='otp')
        live_codes = [row['otp_code'] for row in listed.json()['results'] if row.get('otp_code')]
        self.assertNotIn(str(otp), live_codes)
        self.assertEqual(len(mail.outbox), 0)

    def test_coupon_and_profile_otp_go_to_inbox_not_email(self):
        mail.outbox.clear()
        self.client.force_login(self.owner)
        coupon = self.client.get(reverse('members:coupon_export_request_otp'))
        self.assertEqual(coupon.status_code, 200)
        self.assertContains(coupon, 'notification bell')
        coupon_otp = self.client.session.get('coupon_export_otp')
        self.assertTrue(
            OwnerEventLog.objects.filter(
                otp_purpose=PURPOSE_COUPON, event='otp_issued', otp_code=str(coupon_otp)
            ).exists()
        )
        bad = self.client.post(reverse('members:coupon_export_verify'), {'otp': '000000'})
        self.assertEqual(bad.status_code, 200)
        self.assertTrue(
            OwnerEventLog.objects.filter(event='otp_failed', otp_purpose=PURPOSE_COUPON).exists()
        )

        profile = self.client.post(
            reverse('user_profile'),
            {
                'username': self.owner.username,
                'email': self.owner.email,
                'first_name': 'Inbox',
                'last_name': 'Owner',
            },
        )
        self.assertEqual(profile.status_code, 302)
        self.assertEqual(profile.url, reverse('user_profile_verify'))
        profile_otp = self.client.session.get('profile_otp')
        self.assertTrue(
            OwnerEventLog.objects.filter(
                otp_purpose=PURPOSE_PROFILE, event='otp_issued', otp_code=str(profile_otp)
            ).exists()
        )
        verify_page = self.client.get(reverse('user_profile_verify'))
        self.assertContains(verify_page, 'notification bell')
        self.assertEqual(len(mail.outbox), 0)

    def test_skipped_sms_does_not_raise_unread_badge(self):
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        send_member_sms(
            self.member,
            KIND_NEW,
            membership=self.membership,
            payment=self.payment,
            ref_key='badge-skip',
        )
        unread = self._api('get', 'notifications_unread_count', self._token(self.owner))
        self.assertEqual(unread.json()['unread_count'], 0)
        listed = self._api('get', 'notifications', self._token(self.owner), kind='sms', status='skipped')
        self.assertGreaterEqual(listed.json()['total'], 1)

    @patch('members.utils.member_sms.send_sms')
    def test_birthday_skip_writes_owner_log(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='bday')
        today = timezone.localdate()
        self.member.dob = today
        self.member.phone = ''
        self.member.save(update_fields=['dob', 'phone'])
        result = run_birthday_sms()
        self.assertGreaterEqual(result['skipped'], 1)
        self.assertTrue(
            OwnerEventLog.objects.filter(event='sms_skipped', member=self.member).exists()
        )
        mock_send.assert_not_called()

    def test_forgot_password_still_emails_holder(self):
        mail.outbox.clear()
        resp = self.client.post(
            reverse('forgot_account'),
            {'action': 'forgot_password', 'email': 'notify_owner@example.com'},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(mail.outbox)
        self.assertIn('notify_owner@example.com', mail.outbox[0].to)
        self.assertIn('Password reset OTP', mail.outbox[0].subject)

    def test_account_setup_still_emails_holder(self):
        from members.models import UserProfile

        pending = User.objects.create_user(
            username='__pending_setup_staff__',
            email='setup.holder@example.com',
            password='unused-pass',
            is_staff=True,
        )
        UserProfile.objects.create(
            user=pending,
            account_type=UserProfile.ACCOUNT_STAFF,
            credentials_configured=False,
        )
        mail.outbox.clear()
        from django.core.mail import get_connection

        locmem = get_connection('django.core.mail.backends.locmem.EmailBackend')
        with patch('members.account_setup.get_system_connection', return_value=locmem):
            resp = self.client.post(reverse('first_time_setup'), {'account_type': 'staff'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(mail.outbox)
        self.assertIn('setup.holder@example.com', mail.outbox[0].to)
