"""Excel password must not write .env on Render."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

User = get_user_model()


@override_settings(IS_ON_RENDER=True, SECURE_SSL_REDIRECT=False)
class ProfileExcelRenderTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_superuser(
            username='owner1',
            email='owner1@example.com',
            password='long-enough-pass-99',
        )
        self.client.force_login(self.user)
        session = self.client.session
        session['profile_pending'] = {'excel_password': 'newexcel99'}
        session['profile_otp'] = '123456'
        session['profile_otp_time'] = timezone.now().isoformat()
        session.save()

    @patch('members.profile_views.upsert_env_value')
    def test_excel_password_not_written_on_render(self, mock_upsert):
        url = reverse('user_profile_verify')
        resp = self.client.post(url, {'otp': '123456'}, follow=True)
        self.assertEqual(resp.status_code, 200)
        mock_upsert.assert_not_called()
        messages = [m.message for m in resp.context['messages']]
        self.assertTrue(
            any('Render' in m and 'EXCEL_PASSWORD' in m for m in messages),
            messages,
        )