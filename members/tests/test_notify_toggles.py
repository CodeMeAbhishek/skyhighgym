"""Gym Details notify_* flags gate expiry reminder sends."""

from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import GymProfileSettings, Member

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

    def test_manual_expiry_reminder_blocked_when_toggle_off(self):
        self.profile.notify_membership_expiry = False
        self.profile.save(update_fields=['notify_membership_expiry'])
        resp = self.client.post(reverse('members:send_single_reminder', args=[self.member.pk]))
        self.assertEqual(resp.status_code, 302)
        text = ' '.join(str(m) for m in get_messages(resp.wsgi_request))
        self.assertIn('turned off', text.lower())
