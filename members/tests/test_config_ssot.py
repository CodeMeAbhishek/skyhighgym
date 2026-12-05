"""Configuration / Gym Details SSOT and Configuration IA."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from crm.models import Lead, LeadSource, LeadStatus
from members.models import GymProfileSettings, GymTaxSettings, MembershipSettings

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class ConfigSsotTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            'cfg_owner', 'cfg_owner@skyhigh.test', 'pass'
        )
        self.client = Client()
        self.client.force_login(self.owner)
        self.profile = GymProfileSettings.load()
        self.membership_settings = MembershipSettings.load()
        self.tax = GymTaxSettings.load()

    def test_gym_details_save_does_not_wipe_feature_flags(self):
        self.profile.allow_upgrade_membership = True
        self.profile.allow_addon_days = True
        self.profile.allow_push_fingerprint = True
        self.profile.auto_enroll_new_members = True
        self.profile.attendance_followup_days = 12
        self.profile.save()

        resp = self.client.post(
            reverse('members:gym_details_settings'),
            {
                'name': 'Sky High Gym',
                'short_name': 'SHG',
                'branch': 'Main',
                'address': 'Addr',
                'contact': '999',
                'tagline': '',
                'accent_color': '#E53935',
                'notify_new_member': '1',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.allow_upgrade_membership)
        self.assertTrue(self.profile.allow_addon_days)
        self.assertTrue(self.profile.allow_push_fingerprint)
        self.assertTrue(self.profile.auto_enroll_new_members)
        self.assertEqual(self.profile.attendance_followup_days, 12)

    def test_configuration_freeze_writes_membership_settings(self):
        self.membership_settings.allow_freeze_membership = True
        self.membership_settings.save()
        prior_terms = self.tax.terms_all or 'existing terms'

        resp = self.client.post(
            reverse('members:gym_configuration_settings'),
            {
                'attendance_followup_days': '7',
                'allow_upgrade_membership': '1',
                'allow_push_fingerprint': '1',
                # freeze unchecked → False
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.membership_settings.refresh_from_db()
        self.assertFalse(self.membership_settings.allow_freeze_membership)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.allow_freeze_membership)
        self.tax.refresh_from_db()
        self.assertEqual(self.tax.terms_all, prior_terms)

    def test_configuration_does_not_show_terms_or_happy_hours_or_automation(self):
        resp = self.client.get(reverse('members:gym_configuration_settings'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'name="terms_and_conditions"')
        self.assertNotContains(resp, 'name="allow_happy_hours"')
        self.assertNotContains(resp, 'name="auto_enroll_new_members"')
        self.assertContains(resp, 'name="allow_freeze_membership"')
        self.assertContains(resp, 'Door access')

    def test_configuration_preserves_auto_flags_when_push_toggled(self):
        self.profile.allow_push_fingerprint = True
        self.profile.auto_enroll_new_members = True
        self.profile.auto_block_on_expiry = True
        self.profile.save()

        resp = self.client.post(
            reverse('members:gym_configuration_settings'),
            {
                'attendance_followup_days': '7',
                # push unchecked — automation not on this form
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.allow_push_fingerprint)
        self.assertTrue(self.profile.auto_enroll_new_members)
        self.assertTrue(self.profile.auto_block_on_expiry)

    def test_configuration_page_shows_membership_freeze_flag(self):
        self.membership_settings.allow_freeze_membership = False
        self.membership_settings.save()
        self.profile.allow_freeze_membership = True  # stale profile value
        self.profile.save()

        resp = self.client.get(reverse('members:gym_configuration_settings'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        freeze_idx = html.find('id="allow_freeze_membership"')
        self.assertGreater(freeze_idx, 0)
        snippet = html[freeze_idx:freeze_idx + 200]
        self.assertNotIn('checked', snippet.split('>')[0])

    def test_tax_invoice_saves_terms(self):
        resp = self.client.post(
            reverse('members:tax_invoice_settings'),
            {
                'gstin': '',
                'sac_code': '999723',
                'place_of_supply': 'Gujarat',
                'invoice_prefix': 'SHGF',
                'template_size': 'A4',
                'terms_all': 'Client friendly rules.',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.tax.refresh_from_db()
        self.assertEqual(self.tax.terms_all, 'Client friendly rules.')

    def test_door_automation_saved_on_device_list(self):
        self.profile.auto_enroll_new_members = False
        self.profile.auto_block_on_expiry = False
        self.profile.device_block_grace_days = 0
        self.profile.save()

        resp = self.client.post(
            reverse('members:device_list'),
            {
                'form': 'door_automation',
                'auto_enroll_new_members': '1',
                'auto_block_on_expiry': '1',
                'device_block_grace_days': '3',
                'auto_unblock_on_unfreeze': '1',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.auto_enroll_new_members)
        self.assertTrue(self.profile.auto_block_on_expiry)
        self.assertEqual(self.profile.device_block_grace_days, 3)
        self.assertFalse(self.profile.auto_enroll_on_renewal)

    def test_lead_delete_blocked_when_config_flag_off(self):
        self.profile.allow_delete_enquiry = False
        self.profile.save()
        status = LeadStatus.objects.filter(name__iexact='New').first()
        source = LeadSource.objects.filter(is_active=True).first()
        lead = Lead.objects.create(
            first_name='Cfg',
            last_name='Lead',
            phone='9000000001',
            status=status,
            source=source,
        )
        resp = self.client.post(reverse('crm:lead_delete', kwargs={'pk': lead.pk}))
        self.assertEqual(resp.status_code, 403)
        self.assertTrue(Lead.objects.filter(pk=lead.pk).exists())

    def test_membership_settings_syncs_profile_freeze_flag(self):
        self.membership_settings.allow_freeze_membership = True
        self.membership_settings.save()
        self.profile.allow_freeze_membership = True
        self.profile.save()

        resp = self.client.post(
            reverse('members:membership_settings'),
            {
                'minimum_freeze_days': '1',
                'maximum_freeze_days': '90',
                'default_freeze_fee': '0',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.membership_settings.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertFalse(self.membership_settings.allow_freeze_membership)
        self.assertFalse(self.profile.allow_freeze_membership)
