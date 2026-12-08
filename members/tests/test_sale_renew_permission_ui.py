"""Sale/renew dual-gate: hide CTAs when MemberMembership.add is false; deep URLs 403."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.enhanced_permissions import (
    can_new_member_sale,
    can_renew_member_sale,
    has_model_permission,
    seed_job_role_roles,
)
from members.models import Member, MemberMembership, Role, UserRole

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class SaleRenewPermissionUiTests(TestCase):
    """Member.add/renew without MemberMembership.add must not tease New Sale / Renew."""

    def setUp(self):
        seed_job_role_roles()
        self.today = timezone.localdate()
        self.staff = User.objects.create_user(
            'sale_half_staff', 'sale_half@test.com', 'pass', is_staff=True
        )
        role, _ = Role.objects.get_or_create(
            name='Sale Half Desk',
            defaults={'permissions': {}},
        )
        role.permissions = {
            'Member': {
                'view': True,
                'add': True,
                'change': True,
                'renew': True,
                'edit_profile': False,
            },
            'MemberMembership': {
                'view': True,
                'add': False,
                'change': False,
                'upgrade': False,
                'transfer': False,
                'freeze': False,
                'addon': False,
            },
            'PaymentHistory': {'view': True, 'add': False, 'collect_dues': False},
            'Lead': {'view': True, 'add': False, 'change': False, 'sale': True},
        }
        role.save(update_fields=['permissions'])
        UserRole.objects.filter(user=self.staff).delete()
        UserRole.objects.create(user=self.staff, role=role, is_active=True)

        self.member = Member.objects.create(
            reg_no='SRUI1',
            name='Half Gate Member',
            phone='+919800005555',
            email='halfgate@example.com',
        )
        MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=self.today - timedelta(days=20),
            end_date=self.today + timedelta(days=5),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.client = Client()
        self.client.force_login(self.staff)
        self.member_add_url = reverse('members:member_add')
        self.renew_url = reverse('members:renew_member', kwargs={'pk': self.member.pk})

    def test_helpers_require_membership_add(self):
        self.assertTrue(has_model_permission(self.staff, 'Member', 'add'))
        self.assertTrue(has_model_permission(self.staff, 'Member', 'renew'))
        self.assertFalse(has_model_permission(self.staff, 'MemberMembership', 'add'))
        self.assertFalse(can_new_member_sale(self.staff))
        self.assertFalse(can_renew_member_sale(self.staff))

    def test_new_sale_hidden_on_dashboard_and_lists(self):
        dash = self.client.get(reverse('dashboard')).content.decode()
        self.assertNotIn(f'href="{self.member_add_url}"', dash)
        self.assertNotIn(' New Sale</a>', dash)
        self.assertNotIn('data-member-live-create-sale=', dash)

        members = self.client.get(reverse('members:member_list')).content.decode()
        self.assertNotIn('Add New Member', members)
        self.assertNotIn(f'href="{self.member_add_url}"', members)

        memberships = self.client.get(reverse('members:membership_list')).content.decode()
        self.assertNotIn('New Sale / Member', memberships)
        self.assertNotIn(f'href="{self.member_add_url}"', memberships)

    def test_member_add_deep_link_forbidden(self):
        self.assertEqual(self.client.get(self.member_add_url).status_code, 403)

    def test_renew_hidden_on_list_and_profile(self):
        renewal = self.client.get(reverse('members:renewal_members')).content.decode()
        self.assertNotIn(f'href="{self.renew_url}"', renewal)

        profile = self.client.get(
            reverse('members:member_detail', kwargs={'pk': self.member.pk})
        ).content.decode()
        self.assertNotIn('Add to New Sale', profile)
        self.assertNotIn('Renew Membership', profile)
        self.assertNotIn(f'href="{self.renew_url}"', profile)

    def test_renew_deep_link_forbidden(self):
        self.assertEqual(self.client.get(self.renew_url).status_code, 403)

    def test_both_grants_show_new_sale(self):
        role = Role.objects.get(name='Sale Half Desk')
        perms = dict(role.permissions)
        mm = dict(perms['MemberMembership'])
        mm['add'] = True
        perms['MemberMembership'] = mm
        role.permissions = perms
        role.save(update_fields=['permissions'])
        if hasattr(self.staff, '_vfg_perm_cache'):
            del self.staff._vfg_perm_cache

        self.assertTrue(can_new_member_sale(self.staff))
        self.assertTrue(can_renew_member_sale(self.staff))

        dash = self.client.get(reverse('dashboard')).content.decode()
        self.assertIn(f'href="{self.member_add_url}"', dash)
        self.assertIn(' New Sale</a>', dash)
        self.assertEqual(self.client.get(self.member_add_url).status_code, 200)

        renewal = self.client.get(reverse('members:renewal_members')).content.decode()
        self.assertIn(f'href="{self.renew_url}"', renewal)
        self.assertEqual(self.client.get(self.renew_url).status_code, 200)
