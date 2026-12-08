"""Render must not run desk WhatsApp daily jobs on login."""

from unittest.mock import patch

from django.test import TestCase, override_settings

from members.utils.whatsapp_jobs import maybe_run_whatsapp_daily


@override_settings(
    IS_ON_RENDER=True,
    WHATSAPP_AUTO_DAILY=True,
)
class WhatsAppRenderGuardTests(TestCase):
    @patch('members.utils.whatsapp_jobs.run_expiry_reminders')
    def test_maybe_run_skipped_on_render(self, mock_expiry):
        out = maybe_run_whatsapp_daily()
        self.assertFalse(out['ran'])
        self.assertTrue(out['skipped'])
        self.assertEqual(out['reason'], 'render_uses_cron')
        mock_expiry.assert_not_called()

    @patch('members.utils.whatsapp_jobs.run_expiry_reminders')
    def test_force_still_skipped_on_render(self, mock_expiry):
        out = maybe_run_whatsapp_daily(force=True)
        self.assertTrue(out['skipped'])
        self.assertEqual(out['reason'], 'render_uses_cron')
        mock_expiry.assert_not_called()