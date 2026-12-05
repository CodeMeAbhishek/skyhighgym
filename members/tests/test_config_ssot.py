"""Configuration / Gym Details SSOT: no flag wipe, freeze single source, terms editor."""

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

        resp = self.client.post(
            reverse('members:gym_configuration_settings'),
            {
                'terms_and_conditions': 'Rule one.',
                'attendance_followup_days': '7',
                # freeze unchecked → False
                'allow_upgrade_membership': '1',
                'allow_push_fingerprint': '1',
                'auto_enroll_new_members': '1',
                'auto_enroll_on_renewal': '1',
                'auto_block_on_expiry': '1',
                'device_block_grace_days': '0',
                'auto_unblock_on_unfreeze': '1',
                'auto_enroll_on_transfer': '1',
                'auto_remove_on_member_delete': '1',
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.membership_settings.refresh_from_db()
        self.assertFalse(self.membership_settings.allow_freeze_membership)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.allow_freeze_membership)
        self.tax.refresh_from_db()
        self.assertEqual(self.tax.terms_all, 'Rule one.')

    def test_configuration_preserves_auto_flags_when_push_off(self):
        self.profile.allow_push_fingerprint = True
        self.profile.auto_enroll_new_members = True
        self.profile.auto_block_on_expiry = True
        self.profile.save()

        resp = self.client.post(
            reverse('members:gym_configuration_settings'),
            {
                'terms_and_conditions': (self.tax.terms_all or 'x'),
                'attendance_followup_days': '7',
                # push unchecked — automation inputs absent from form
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
        self.assertContains(resp, 'name="allow_freeze_membership"')
        # Checkbox must reflect MembershipSettings (unchecked), not stale profile True
        html = resp.content.decode('utf-8')
        freeze_idx = html.find('id="allow_freeze_membership"')
        self.assertGreater(freeze_idx, 0)
        snippet = html[freeze_idx:freeze_idx + 200]
        self.assertNotIn('checked', snippet.split('>')[0])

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
                # freeze unchecked
            },
        )
        self.assertEqual(resp.status_code, 302)
        self.membership_settings.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertFalse(self.membership_settings.allow_freeze_membership)
        self.assertFalse(self.profile.allow_freeze_membership)
