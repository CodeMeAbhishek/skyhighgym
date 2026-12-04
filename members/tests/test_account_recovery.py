"""Forgot-password recovery is email-only (matches login)."""

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone


@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class AccountRecoveryEmailOnlyTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            'owner1', 'owner@example.com', 'OldPass123!'
        )

    def test_login_and_forgot_pages_are_email_oriented(self):
        login_html = self.client.get(reverse('custom_login')).content.decode()
        self.assertIn('Forgot password?', login_html)
        self.assertNotIn('Forgot username or password?', login_html)

        forgot_html = self.client.get(reverse('forgot_account')).content.decode()
        self.assertIn('name="email"', forgot_html)
        self.assertNotIn('Forgot username', forgot_html)
        self.assertNotIn('Username or email', forgot_html)

    def test_forgot_password_accepts_email_and_stores_otp_session(self):
        resp = self.client.post(reverse('forgot_account'), {
            'action': 'forgot_password',
            'email': 'owner@example.com',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse('forgot_password_otp'))
        self.assertEqual(self.client.session.get('pwd_reset_user_id'), self.user.pk)
        self.assertTrue(self.client.session.get('pwd_reset_otp'))

    def test_forgot_password_rejects_username_only_identifier(self):
        resp = self.client.post(reverse('forgot_account'), {
            'action': 'forgot_password',
            'email': 'owner1',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse('forgot_account'))
        self.assertIsNone(self.client.session.get('pwd_reset_otp'))

    def test_otp_then_reset_password(self):
        session = self.client.session
        session['pwd_reset_user_id'] = self.user.pk
        session['pwd_reset_otp'] = '654321'
        session['pwd_reset_otp_time'] = timezone.now().isoformat()
        session['pwd_reset_verified'] = False
        session.save()

        resp = self.client.post(reverse('forgot_password_otp'), {'otp': '654321'})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse('forgot_password_reset'))
        self.assertTrue(self.client.session.get('pwd_reset_verified'))

        resp = self.client.post(reverse('forgot_password_reset'), {
            'password': 'NewPass123!',
            'password_confirm': 'NewPass123!',
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, reverse('custom_login'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('NewPass123!'))
