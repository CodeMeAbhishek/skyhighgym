"""Owner-only gym settings: hide from staff UI + harden server gates."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    has_model_permission,
    seed_job_role_roles,
)
from members.models import Employee, Role, UserRole
from members.utils.owner_export import can_manage_gym_settings, is_gym_owner_exporter

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class OwnerOnlySettingsHideTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))

        self.staff = User.objects.create_user(
            username='desk_settings',
            email='desk_settings@skyhigh.test',
            password='x',
            is_staff=True,
        )
        self.emp = Employee.objects.create(
            name='Desk Settings',
            phone='+919999000111',
            email='desk_settings@skyhigh.test',
            job_roles=[
                Employee.JOB_RECEPTIONIST,
                Employee.JOB_SALES_CONSULTANT,
                Employee.JOB_PERSONAL_TRAINER,
            ],
            user=self.staff,
        )
        assign_role_for_employee(self.emp)
        if hasattr(self.staff, '_vfg_perm_cache'):
            del self.staff._vfg_perm_cache

        self.owner = User.objects.create_user(
            username='owner_settings',
            email='owner_settings@skyhigh.test',
            password='x',
            is_staff=True,
            is_superuser=True,
        )
        # Ensure Gym Owner RBAC too (non-dev superuser path covers helper)
        gym_owner = Role.objects.get(name='Gym Owner')
        UserRole.objects.get_or_create(user=self.owner, role=gym_owner, defaults={'is_active': True})

        self.staff_client = Client()
        self.staff_client.force_login(self.staff)
        self.owner_client = Client()
        self.owner_client.force_login(self.owner)

    def test_helper_staff_false_owner_true(self):
        self.assertFalse(can_manage_gym_settings(self.staff))
        self.assertFalse(is_gym_owner_exporter(self.staff))
        self.assertTrue(can_manage_gym_settings(self.owner))

    def test_staff_dashboard_hides_owner_settings_links(self):
        resp = self.staff_client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertNotIn('gym-configuration', html)
        self.assertNotIn('>Configuration<', html)
        self.assertNotIn('Door access', html)
        self.assertNotIn('SMS settings', html)
        self.assertNotIn('Gym Details', html)
        self.assertNotIn('Security Settings', html)
        self.assertNotIn('Tax &amp; Invoice', html)
        self.assertNotIn('Tax & Invoice', html)
        self.assertNotIn('Enquiry settings', html)
        # Password change fields are owner-only on My Profile
        profile = self.staff_client.get(reverse('user_profile'))
        self.assertEqual(profile.status_code, 200)
        profile_html = profile.content.decode()
        self.assertNotIn('name="password"', profile_html)
        self.assertNotIn('Change password', profile_html)

    def test_staff_forbidden_on_owner_settings_urls(self):
        urls = [
            reverse('members:gym_configuration_settings'),
            reverse('members:gym_details_settings'),
            reverse('members:device_list'),
            reverse('members:sms_settings'),
            reverse('members:membership_settings'),
            reverse('members:tax_invoice_settings'),
            reverse('members:security_settings'),
            reverse('crm:settings'),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.staff_client.get(url).status_code, 403)

    def test_staff_cannot_post_password_change(self):
        resp = self.staff_client.post(
            reverse('user_profile'),
            {
                'username': self.staff.username,
                'email': self.staff.email,
                'first_name': '',
                'last_name': '',
                'password': 'BrandNewPass99!',
                'password_confirm': 'BrandNewPass99!',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Only gym owners can change passwords')
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.check_password('BrandNewPass99!'))

    def test_owner_can_open_settings(self):
        urls = [
            reverse('members:gym_configuration_settings'),
            reverse('members:gym_details_settings'),
            reverse('members:device_list'),
            reverse('members:sms_settings'),
            reverse('members:membership_settings'),
            reverse('members:tax_invoice_settings'),
            reverse('members:security_settings'),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.owner_client.get(url).status_code, 200)

    def test_owner_dashboard_shows_configuration(self):
        resp = self.owner_client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('gym-configuration', html)
        self.assertIn('Door access', html)
        self.assertIn('SMS settings', html)
        self.assertIn('Gym Details', html)

    def test_staff_still_opens_desk_surfaces(self):
        self.assertEqual(self.staff_client.get(reverse('members:member_list')).status_code, 200)
        self.assertEqual(self.staff_client.get(reverse('crm:lead_list')).status_code, 200)

    def test_staff_header_shows_live_device_status(self):
        from django.core.cache import cache
        from django.utils import timezone

        from gym_manager.context_processors import HEADER_DEVICE_CACHE_KEY
        from members.models import Device

        cache.delete(HEADER_DEVICE_CACHE_KEY)
        Device.objects.create(
            name='Primary',
            serial_number='TESTSNHEADER001',
            is_active=True,
            last_seen_at=timezone.now(),
        )
        resp = self.staff_client.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'aria-label="Device status"')
        self.assertContains(resp, 'Device Online')

    def test_role_manage_grants_settings_without_superuser(self):
        manager = User.objects.create_user(
            username='role_mgr',
            email='role_mgr@skyhigh.test',
            password='x',
            is_staff=True,
        )
        UserRole.objects.create(
            user=manager,
            role=Role.objects.get(name='Gym Owner'),
            is_active=True,
        )
        if hasattr(manager, '_vfg_perm_cache'):
            del manager._vfg_perm_cache
        self.assertTrue(can_manage_gym_settings(manager))
        c = Client()
        c.force_login(manager)
        self.assertEqual(c.get(reverse('members:gym_configuration_settings')).status_code, 200)
