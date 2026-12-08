"""Web cron webhook for membership due SMS (15/7/1) + birthday + emails + owner digest."""

from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.utils.member_notify import maybe_run_member_sms_daily


@override_settings(SECURE_SSL_REDIRECT=False, CRON_SECRET_TOKEN='test-cron-token')
class CronExpiryRemindersTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.url = reverse(
            'members:cron_expiry_reminders',
            kwargs={'token': 'test-cron-token'},
        )

    def test_forbidden_without_valid_token(self):
        bad = reverse('members:cron_expiry_reminders', kwargs={'token': 'wrong'})
        resp = self.client.post(bad)
        self.assertEqual(resp.status_code, 403)

    def test_get_not_allowed(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 405)

    @patch('members.utils.expiry_reminders.run_expiry_reminders_job')
    def test_post_runs_full_expiry_job(self, mock_job):
        mock_job.return_value = {
            'sms_due': {'sent': 2, 'skipped': 0, 'failed': 0},
            'sms_birthday': {'sent': 1, 'skipped': 0, 'failed': 0},
            'member_email': {'skipped': False, 'sent': 3, 'failed': 0, 'reason': ''},
            'owner_digest': {'skipped': False, 'sent': True, 'reason': ''},
        }
        resp = self.client.post(self.url)
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['due']['sent'], 2)
        self.assertEqual(data['birthday']['sent'], 1)
        self.assertEqual(data['member_email']['sent'], 3)
        self.assertTrue(data['owner_digest']['sent'])
        mock_job.assert_called_once_with()

    @override_settings(IS_ON_RENDER=True)
    @patch('members.utils.member_notify.run_due_sms')
    def test_login_backup_skipped_on_render(self, mock_due):
        out = maybe_run_member_sms_daily()
        self.assertTrue(out['skipped'])
        self.assertEqual(out['reason'], 'render_uses_cron')
        mock_due.assert_not_called()