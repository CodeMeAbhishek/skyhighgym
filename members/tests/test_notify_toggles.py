"""Gym Details notify_* flags gate expiry reminder sends; Config gates login alerts."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import GymProfileSettings, Member
from members.signals import send_login_logout_notification_email

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class NotifyToggleTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('notify_admin', 'n@t.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)
        self.member = Member.objects.create(
            name='Notify Member',
            phone='+919900001111',
            reg_no='NT-001',
            email='member@example.com',
        )
        self.profile = GymProfileSettings.load()

    def test_manual_expiry_reminder_still_sends_when_toggle_off(self):
        self.profile.allow_email = False
        self.profile.notify_membership_expiry = False
        self.profile.save(update_fields=['allow_email', 'notify_membership_expiry'])
        resp = self.client.post(reverse('members:send_single_reminder', args=[self.member.pk]))
        self.assertEqual(resp.status_code, 302)
        text = ' '.join(str(m) for m in get_messages(resp.wsgi_request))
        self.assertIn('sent successfully', text.lower())

    def test_login_alert_skipped_when_config_off(self):
        from django.core import mail

        from members.models import OwnerEventLog, OwnerNotification

        mail.outbox.clear()
        self.profile.allow_owner_login_email = False
        self.profile.save(update_fields=['allow_owner_login_email'])
        send_login_logout_notification_email(self.admin, 'LOGIN', request=None)
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(OwnerEventLog.objects.filter(kind='login', actor=self.admin).exists())
        self.assertFalse(OwnerNotification.objects.filter(event__kind='login').exists())

    def test_login_alert_sent_when_config_on(self):
        from django.core import mail

        from members.models import OwnerNotification

        mail.outbox.clear()
        self.profile.allow_owner_login_email = True
        self.profile.save(update_fields=['allow_owner_login_email'])
        send_login_logout_notification_email(self.admin, 'LOGIN', request=None)
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(OwnerNotification.objects.filter(event__kind='login').exists())

