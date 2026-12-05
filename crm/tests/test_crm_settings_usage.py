"""CRMSettings drives stale-lead windows and interaction follow-up defaults."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from crm.bootstrap import ensure_crm_defaults
from crm.forms import LeadInteractionForm
from crm.models import CRMSettings, Lead, LeadSource, LeadStatus


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class CRMSettingsUsageTests(TestCase):
    def setUp(self):
        ensure_crm_defaults(force_check=True)
        self.admin = User.objects.create_superuser('crm_cfg_admin', 'cfg@test.com', 'pass')
        self.client = Client()
        self.source = LeadSource.objects.filter(is_active=True).first()
        self.status = LeadStatus.objects.filter(name__iexact='New').first()

    def test_lead_interaction_form_uses_default_follow_up_days(self):
        settings = CRMSettings.get_settings()
        settings.default_follow_up_days = 5
        settings.save(update_fields=['default_follow_up_days', 'updated_at'])

        form = LeadInteractionForm()
        expected = timezone.now().date() + timedelta(days=5)
        self.assertEqual(form.fields['next_action_date'].initial, expected)

    def test_dashboard_quiet_enquiries_respects_stale_lead_days(self):
        settings = CRMSettings.get_settings()
        settings.stale_lead_days = 3
        settings.save(update_fields=['stale_lead_days', 'updated_at'])

        quiet = Lead.objects.create(
            first_name='Quiet',
            last_name='Enquiry',
            phone='9000000101',
            source=self.source,
            status=self.status,
            last_contacted=timezone.now() - timedelta(days=5),
        )
        Lead.objects.create(
            first_name='Recent',
            last_name='Touch',
            phone='9000000102',
            source=self.source,
            status=self.status,
            last_contacted=timezone.now() - timedelta(days=1),
        )

        self.client.force_login(self.admin)
        resp = self.client.get(reverse('crm:dashboard'))
        self.assertEqual(resp.status_code, 200)
        stale_names = {lead.full_name for lead in resp.context['stale_leads']}
        self.assertIn(quiet.full_name, stale_names)
        self.assertNotIn('Recent Touch', stale_names)