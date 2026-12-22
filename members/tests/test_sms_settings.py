"""SMS settings gateway hub (Door-access shape)."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import GymProfileSettings, Role, UserRole
from members.utils.textbee import (
    TextBeeDevice,
    TextBeeResult,
    _device_link_code_parts,
    dashboard_login,
    send_sms,
    textbee_api_v1,
)

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class SmsSettingsPageTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='sms_owner',
            email='sms_owner@skyhigh.test',
            password='x',
            is_staff=True,
            is_superuser=True,
        )
        gym_owner = Role.objects.filter(name='Gym Owner').first()
        if gym_owner:
            UserRole.objects.get_or_create(
                user=self.owner, role=gym_owner, defaults={'is_active': True}
            )
        self.client = Client()
        self.client.force_login(self.owner)
        self.profile = GymProfileSettings.load()
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])

    @override_settings(TEXTBEE_API_KEY='')
    def test_owner_page_unconfigured(self):
        resp = self.client.get(reverse('members:sms_settings'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('API key not set', html)
        self.assertIn('SMS off', html)
        self.assertIn('Configuration', html)

    @override_settings(TEXTBEE_API_KEY='test-key', TEXTBEE_BASE_URL='https://sms.example.test')
    @patch('members.utils.textbee.list_devices')
    def test_owner_page_shows_devices_and_badge(self, mock_list):
        mock_list.return_value = (
            [
                TextBeeDevice(
                    id='dev1',
                    name='Gym phone',
                    brand='Samsung',
                    model='A14',
                    enabled=True,
                    is_default=True,
                    battery=80,
                    last_seen='2026-12-08T10:00:00Z',
                )
            ],
            '',
        )
        self.profile.allow_sms = True
        self.profile.save(update_fields=['allow_sms'])
        resp = self.client.get(reverse('members:sms_settings'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('Allow SMS on', html)
        self.assertIn('Gym phone', html)
        self.assertIn('sms.example.test', html)
        self.assertIn('dev1', html)

    @override_settings(
        TEXTBEE_API_KEY='test-key',
        TEXTBEE_EMAIL='gw@example.com',
        TEXTBEE_PASSWORD='secret',
    )
    @patch('members.utils.textbee.approve_device_link')
    @patch('members.utils.textbee.list_devices')
    def test_approve_pairing_posts(self, mock_list, mock_approve):
        mock_list.return_value = ([], '')
        mock_approve.return_value = (True, 'Phone linked.')
        resp = self.client.post(
            reverse('members:sms_settings'),
            {'form': 'sms_device_link', 'pairing_code': 'ABCD-1234', 'device_name': 'Desk'},
        )
        self.assertEqual(resp.status_code, 302)
        mock_approve.assert_called_once()
        args, kwargs = mock_approve.call_args
        self.assertEqual(args[0], 'ABCD-1234')
        self.assertEqual(kwargs.get('name'), 'Desk')


class TextBeeBaseUrlTests(TestCase):
    def test_device_link_typed_code_keeps_hyphen(self):
        clean, typed = _device_link_code_parts('n4zf-7kbs')
        self.assertEqual(clean, 'N4ZF7KBS')
        self.assertEqual(typed, 'N4ZF-7KBS')

    @override_settings(TEXTBEE_BASE_URL='')
    def test_default_origin(self):
        self.assertTrue(textbee_api_v1('/gateway/send-sms').startswith('https://api.textbee.dev/'))

    @override_settings(TEXTBEE_BASE_URL='https://sms.skyhighgym.fitness')
    def test_custom_origin(self):
        self.assertEqual(
            textbee_api_v1('/gateway/send-sms'),
            'https://sms.skyhighgym.fitness/api/v1/gateway/send-sms',
        )

    @override_settings(
        TEXTBEE_API_KEY='k',
        TEXTBEE_BASE_URL='https://sms.skyhighgym.fitness',
        TEXTBEE_DEVICE_ID='',
    )
    @patch('members.utils.textbee.requests.post')
    def test_send_sms_uses_base_url(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.content = b'{"smsBatchId":"b1"}'
        mock_post.return_value.json.return_value = {'smsBatchId': 'b1'}
        result = send_sms('+919999000111', 'hello')
        self.assertTrue(result.ok)
        self.assertIsInstance(result, TextBeeResult)
        url = mock_post.call_args.args[0]
        self.assertEqual(url, 'https://sms.skyhighgym.fitness/api/v1/gateway/send-sms')

    @override_settings(
        TEXTBEE_EMAIL='gym@example.com',
        TEXTBEE_PASSWORD='secret',
        TEXTBEE_LOGIN_BYPASS_SECRET='a' * 32,
        TEXTBEE_BASE_URL='https://sms.skyhighgym.fitness',
    )
    @patch('members.utils.textbee.requests.post')
    def test_dashboard_login_uses_bypass_header(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.content = b'{"data":{"accessToken":"jwt"}}'
        mock_post.return_value.json.return_value = {'data': {'accessToken': 'jwt'}}
        token, err = dashboard_login()
        self.assertEqual(token, 'jwt')
        self.assertEqual(err, '')
        headers = mock_post.call_args.kwargs['headers']
        payload = mock_post.call_args.kwargs['json']
        self.assertEqual(headers['x-textbee-login-bypass'], 'a' * 32)
        self.assertNotIn('turnstileToken', payload)

    @override_settings(
        TEXTBEE_EMAIL='gym@example.com',
        TEXTBEE_PASSWORD='secret',
        TEXTBEE_LOGIN_BYPASS_SECRET='',
        TEXTBEE_BASE_URL='https://sms.skyhighgym.fitness',
    )
    @patch('members.utils.textbee.requests.post')
    def test_dashboard_login_keeps_dummy_token_without_bypass(self, mock_post):
        mock_post.return_value.status_code = 200
        mock_post.return_value.content = b'{"data":{"accessToken":"jwt"}}'
        mock_post.return_value.json.return_value = {'data': {'accessToken': 'jwt'}}
        token, err = dashboard_login()
        self.assertEqual(token, 'jwt')
        self.assertEqual(err, '')
        payload = mock_post.call_args.kwargs['json']
        self.assertEqual(payload['turnstileToken'], 'XXXX.DUMMY.TOKEN.XXXX')
