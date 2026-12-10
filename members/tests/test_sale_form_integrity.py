"""Renew is all-or-nothing; edit-profile flag enforced server-side; legacy add route gone."""

from datetime import date, timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import NoReverseMatch, reverse

from members.models import (
    GymProfileSettings,
    Member,
    MemberMembership,
    MembershipPackage,
)


@override_settings(DEVICE_COMMANDS_LIVE=False)
class RenewAtomicityTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('renew_admin', 'r@example.com', 'pass')
        self.client.force_login(self.admin)
        self.member = Member.objects.create(
            reg_no='RN1', name='Renew Person', phone='+919811100077',
            email='old@example.com',
        )
        self.package = MembershipPackage.objects.create(
            name='Monthly Renew',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=1000,
            rack_rate=1000,
            is_active=True,
        )
        self.url = reverse('members:renew_member', args=[self.member.pk])

    def _post(self, start):
        return self.client.post(self.url, {
            'program_selection': 'GP',
            'package': self.package.pk,
            'renewal_start_date': start.isoformat(),
            'add_on_days': 0,
            'amount': '1000',
            'rem_amount': '0',
            'payment_method': 'CASH',
            'phone': '9811100077',
            'email': 'new@example.com',
        })

    def test_overlap_error_does_not_save_profile_changes(self):
        today = date.today()
        MemberMembership.objects.create(
            member=self.member, membership_type='Gym', program_type='GP',
            plan='Monthly', package=self.package,
            start_date=today, end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        resp = self._post(today + timedelta(days=5))
        self.assertEqual(resp.status_code, 200)
        self.member.refresh_from_db()
        self.assertEqual(self.member.email, 'old@example.com')

    def test_midway_failure_rolls_back_membership_and_profile(self):
        with mock.patch(
            'members.utils.invoice_lines.create_invoice_lines',
            side_effect=RuntimeError('boom'),
        ):
            resp = self._post(date.today())
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(MemberMembership.objects.filter(member=self.member).exists())
        self.member.refresh_from_db()
        self.assertEqual(self.member.email, 'old@example.com')

    def test_successful_renew_still_saves(self):
        resp = self._post(date.today())
        self.assertEqual(resp.status_code, 302, getattr(resp, 'url', ''))
        self.assertTrue(MemberMembership.objects.filter(member=self.member).exists())
        self.member.refresh_from_db()
        self.assertEqual(self.member.email, 'new@example.com')


class EditProfileFlagTests(TestCase):
    """Edit profile: Config gates staff; owners bypass."""

    def setUp(self):
        self.member = Member.objects.create(reg_no='EP1', name='Edit Person', phone='+919811100088')
        self.url = reverse('members:member_edit', args=[self.member.pk])
        gym = GymProfileSettings.load()
        gym.allow_edit_member_profile = False
        gym.save()

    def test_staff_blocked_when_config_flag_off(self):
        staff = User.objects.create_user('ep_staff', password='pw', is_staff=True)
        self.client.force_login(staff)
        with mock.patch('members.views.has_model_permission', return_value=True):
            resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 403)

    def test_owner_allowed_even_if_flag_off(self):
        owner = User.objects.create_superuser('ep_owner', 'o@example.com', 'pw')
        self.client.force_login(owner)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)

    def test_configuration_page_shows_edit_profile_flag(self):
        owner = User.objects.create_superuser('ep_cfg', 'c@example.com', 'pw')
        self.client.force_login(owner)
        resp = self.client.get(reverse('members:gym_configuration_settings'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'name="allow_edit_member_profile"')


class LegacyAddRouteRemovedTests(TestCase):
    def test_legacy_route_gone(self):
        with self.assertRaises(NoReverseMatch):
            reverse('members:member_add_legacy')


@override_settings(DEVICE_COMMANDS_LIVE=False)
class RenewFormShellTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('renew_shell', 'rs@example.com', 'pass')
        self.client.force_login(self.admin)
        self.member = Member.objects.create(
            reg_no='RS1', name='Shell Person', phone='+919811100099',
        )

    def test_renew_and_resale_show_reg_reissue_for_owner(self):
        for url_name in ('members:renew_member', 'members:resale_member'):
            url = reverse(url_name, args=[self.member.pk])
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, url_name)
            self.assertContains(resp, 'regReissueSection', msg_prefix=url_name)
            self.assertContains(resp, 'id_reissue_reg_no', msg_prefix=url_name)
            self.assertTrue(resp.context.get('can_change_member_reg_no'), url_name)

    def test_renew_page_uses_wizard_shell_and_sale_calculator(self):
        url = reverse('members:renew_member', args=[self.member.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        self.assertIn('wizard-section', body)
        self.assertIn('saleCalculator', body)
        self.assertIn('saleModeAmounts', body)
        self.assertIn('Current status', body)
        self.assertIn('program_selection', body)
        self.assertIn('shg_payment_extras.js', body)
        self.assertIn('id_renewal_package', body)
        self.assertNotIn('renewPkgPicker', body)
        self.assertIn('sale-member-profile', body)
        self.assertNotIn('@keyframes bounce', body)
        self.assertNotIn('renewal-form .btn-primary', body)

    def test_renew_page_defaults_dates_and_collapses_optional_profile(self):
        url = reverse('members:renew_member', args=[self.member.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        body = resp.content.decode()
        # Outer member/billing block starts collapsed (no open attr on outer details)
        self.assertRegex(
            body,
            r'<details class="sale-profile-section sale-member-profile mb-3">',
        )
        form = resp.context['form']
        self.assertIsNotNone(form.fields['renewal_start_date'].initial)
        self.assertIsNotNone(form.fields['pp_start_date'].initial)
        self.assertEqual(form.fields['payment_method'].initial, 'OTHER')
