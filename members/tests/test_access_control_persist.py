"""Owner Access Control edits must survive migrate / ensure_default_roles."""

import copy

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.enhanced_permissions import (
    _GYMOWL_SYNCED_JOB_ROLES,
    _JOB_ROLE_PERMISSIONS,
    ensure_default_roles,
    ensure_membership_ops_permissions,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.models import GymProfileSettings, Role


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class AccessControlPersistTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        self.owner = User.objects.create_superuser('ac_owner', 'ac@example.com', 'x')
        self.client = Client()
        self.client.force_login(self.owner)

    def test_owner_branch_manager_ticks_survive_ensure_default_roles(self):
        role = Role.objects.get(name='Branch Manager')
        # Owner turns on Member.delete (preset is False) and turns off refund (preset True).
        perms = dict(role.permissions or {})
        member = dict(perms.get('Member') or {})
        member['delete'] = True
        perms['Member'] = member
        pay = dict(perms.get('PaymentHistory') or {})
        pay['refund'] = False
        perms['PaymentHistory'] = pay
        role.permissions = perms
        role.save(update_fields=['permissions'])

        ensure_default_roles(assign_users=False)

        role.refresh_from_db()
        self.assertTrue(
            (role.permissions.get('Member') or {}).get('delete'),
            'Branch Manager Member.delete must not be wiped by ensure_default_roles',
        )
        self.assertFalse(
            (role.permissions.get('PaymentHistory') or {}).get('refund'),
            'Branch Manager PaymentHistory.refund=False must persist',
        )

    def test_desk_roles_also_survive_ensure_default_roles(self):
        """Receptionist / Sales / PT owner ticks must not reset on migrate either."""
        role = Role.objects.get(name='Receptionist')
        perms = dict(role.permissions or {})
        member = dict(perms.get('Member') or {})
        member['delete'] = True  # preset False
        perms['Member'] = member
        role.permissions = perms
        role.save(update_fields=['permissions'])

        ensure_default_roles(assign_users=False)
        force_sync_job_role_permissions()  # default = no overwrite

        role.refresh_from_db()
        self.assertTrue((role.permissions.get('Member') or {}).get('delete'))

    def test_access_control_post_persists_branch_manager_delete(self):
        url = reverse('members:access_control')
        # Minimal grants + Member.delete so save is not rejected as empty.
        post = {
            'role_slug': 'branch_manager',
            'Member__view': 'on',
            'Member__delete': 'on',
            'PaymentHistory__view': 'on',
        }
        resp = self.client.post(url, post)
        self.assertEqual(resp.status_code, 302)

        ensure_default_roles(assign_users=False)
        force_sync_job_role_permissions()

        role = Role.objects.get(name='Branch Manager')
        self.assertTrue((role.permissions.get('Member') or {}).get('delete'))
        self.assertTrue((role.permissions.get('Member') or {}).get('view'))

        # Explicit full restore still works when requested.
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))
        role.refresh_from_db()
        self.assertFalse((role.permissions.get('Member') or {}).get('delete'))

        # Explicit GymOWl desk restore still works when requested.
        force_sync_job_role_permissions(_GYMOWL_SYNCED_JOB_ROLES)
        self.assertIn('Receptionist', _GYMOWL_SYNCED_JOB_ROLES)

    def test_triple_ensure_default_roles_like_three_deploys(self):
        """Simulate three migrate/deploy cycles without wiping owner matrix edits."""
        cases = {
            'Gym Owner': {
                'Member': {'delete': False},  # preset True — owner turns off
                'PaymentHistory': {'refund': False},
            },
            'Branch Manager': {
                'Member': {'delete': True, 'renew': False, 'change_reg_no': True},
                'MemberMembership': {'upgrade': False, 'addon': True},
            },
            'Sales Consultant': {
                'Lead': {'manage': True},
                'MemberMembership': {'upgrade': True},
            },
            'Personal Trainer': {
                'MemberReportCard': {'change': False},
            },
        }
        snapshots_before = {}
        for role_name, patches in cases.items():
            role = Role.objects.get(name=role_name)
            perms = copy.deepcopy(role.permissions or {})
            for model, actions in patches.items():
                block = dict(perms.get(model) or {})
                block.update(actions)
                perms[model] = block
            role.permissions = perms
            role.save(update_fields=['permissions'])
            snapshots_before[role_name] = copy.deepcopy(perms)

        for _ in range(3):
            ensure_default_roles(assign_users=False)
            force_sync_job_role_permissions()

        for role_name, expected in snapshots_before.items():
            role = Role.objects.get(name=role_name)
            live = role.permissions or {}
            for model, actions in expected.items():
                if model not in live:
                    self.fail(f'{role_name} lost model block {model} after deploy simulation')
                for action, value in actions.items():
                    self.assertEqual(
                        (live.get(model) or {}).get(action),
                        value,
                        f'{role_name} {model}.{action} changed after deploy simulation',
                    )

    def test_owner_addon_override_survives_membership_ops_ensure(self):
        role = Role.objects.get(name='Branch Manager')
        perms = dict(role.permissions or {})
        mm = dict(perms.get('MemberMembership') or {})
        mm['addon'] = True
        perms['MemberMembership'] = mm
        role.permissions = perms
        role.save(update_fields=['permissions'])

        for _ in range(3):
            ensure_membership_ops_permissions()
            ensure_default_roles(assign_users=False)

        role.refresh_from_db()
        self.assertTrue((role.permissions.get('MemberMembership') or {}).get('addon'))

    def test_gym_configuration_untouched_by_ensure_default_roles(self):
        gym = GymProfileSettings.load()
        gym.allow_upgrade_membership = True
        gym.allow_edit_member_profile = False
        gym.allow_referral = True
        gym.attendance_followup_days = 19
        gym.save()

        for _ in range(3):
            ensure_default_roles(assign_users=False)

        gym.refresh_from_db()
        self.assertTrue(gym.allow_upgrade_membership)
        self.assertFalse(gym.allow_edit_member_profile)
        self.assertTrue(gym.allow_referral)
        self.assertEqual(gym.attendance_followup_days, 19)
