"""Trial Management CRM hub."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from crm.bootstrap import ensure_crm_defaults
from crm.models import Lead, LeadSource, LeadStatus
from members.enhanced_permissions import has_model_permission


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class TrialManagementTests(TestCase):
    def setUp(self):
        ensure_crm_defaults(force_check=True)
        self.admin = User.objects.create_superuser('trial_admin', 't@b.com', 'pass')
        self.no_crm = User.objects.create_user('nocrm', 'n@b.com', 'pass', is_staff=True)
        self.client = Client()
        self.source = LeadSource.objects.filter(is_active=True).first()
        self.status = LeadStatus.objects.filter(name__iexact='New').first()
        self.booked = Lead.objects.create(
            first_name='Trial',
            last_name='Booked',
            phone='9000000001',
            source=self.source,
            status=self.status,
            trial_booked=True,
            trial_confirmed=False,
        )
        self.plain = Lead.objects.create(
            first_name='No',
            last_name='Trial',
            phone='9000000002',
            source=self.source,
            status=self.status,
            trial_booked=False,
        )

    def test_hub_200_lists_only_booked(self):
        self.client.force_login(self.admin)
        self.assertTrue(has_model_permission(self.admin, 'Lead', 'view'))
        resp = self.client.get(reverse('crm:trial_management'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Trial Booked')
        self.assertNotContains(resp, 'No Trial')

    def test_hub_denied_without_lead_view(self):
        self.client.force_login(self.no_crm)
        resp = self.client.get(reverse('crm:trial_management'))
        self.assertIn(resp.status_code, (302, 403))

    def test_confirm_post(self):
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('crm:trial_confirm', args=[self.booked.pk]),
            {'action': 'confirm'},
        )
        self.assertEqual(resp.status_code, 302)
        self.booked.refresh_from_db()
        self.assertTrue(self.booked.trial_confirmed)

    def test_unconfirm_post(self):
        self.booked.trial_confirmed = True
        self.booked.save(update_fields=['trial_confirmed'])
        self.client.force_login(self.admin)
        resp = self.client.post(
            reverse('crm:trial_confirm', args=[self.booked.pk]),
            {'action': 'unconfirm'},
        )
        self.assertEqual(resp.status_code, 302)
        self.booked.refresh_from_db()
        self.assertFalse(self.booked.trial_confirmed)
