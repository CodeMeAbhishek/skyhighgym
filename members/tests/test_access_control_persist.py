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

    def test_access_control_has_no_export_column_and_clears_export_ticks(self):
        """Sheet downloads are owner/OTP only — Export is not staff-grantable in Access Control."""
        from members.staff_views import _ACTION_LABELS, _PERM_ACTIONS

        self.assertNotIn('export', _PERM_ACTIONS)
        self.assertNotIn('export', _ACTION_LABELS)

        role = Role.objects.get(name='Branch Manager')
        perms = dict(role.permissions or {})
        pay = dict(perms.get('PaymentHistory') or {})
        pay['view'] = True
        pay['export'] = True
        perms['PaymentHistory'] = pay
        role.permissions = perms
        role.save(update_fields=['permissions'])

        url = reverse('members:access_control')
        page = self.client.get(url, {'role': 'branch_manager'})
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'PaymentHistory__export')
        self.assertNotContains(page, '>Export<')

        post = {
            'role_slug': 'branch_manager',
            'PaymentHistory__view': 'on',
            'Member__view': 'on',
            'StaffShift__view': 'on',
        }
        resp = self.client.post(url, post)
        self.assertEqual(resp.status_code, 302)
        role.refresh_from_db()
        self.assertFalse((role.permissions.get('PaymentHistory') or {}).get('export'))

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

    def _bm_user(self):
        from members.enhanced_permissions import assign_role_to_user
        user = User.objects.create_user('ac_bm', 'bm@example.com', 'x', is_staff=True)
        assign_role_to_user(user, 'Branch Manager')
        return user

    def test_unticked_verb_is_denied_even_when_edit_is_ticked(self):
        """What the owner sees unticked must be denied — no silent fallback to Edit."""
        from members.enhanced_permissions import has_model_permission
        post = {
            'role_slug': 'branch_manager',
            'Member__view': 'on',
            'MemberMembership__view': 'on',
            'MemberMembership__change': 'on',
            'MemberMembership__upgrade': 'on',
            # freeze / addon / transfer left unticked
        }
        self.client.post(reverse('members:access_control'), post)
        role = Role.objects.get(name='Branch Manager')
        mm = role.permissions['MemberMembership']
        self.assertIs(mm.get('freeze'), False)
        self.assertIs(mm.get('addon'), False)

        user = self._bm_user()
        self.assertTrue(has_model_permission(user, 'MemberMembership', 'upgrade'))
        self.assertFalse(has_model_permission(user, 'MemberMembership', 'freeze'))
        self.assertFalse(has_model_permission(User.objects.get(pk=user.pk), 'MemberMembership', 'addon'))

        for _ in range(2):
            ensure_default_roles(assign_users=False)
        role.refresh_from_db()
        self.assertIs(role.permissions['MemberMembership'].get('freeze'), False)

    def test_save_keeps_permission_blocks_not_shown_on_page(self):
        role = Role.objects.get(name='Gym Owner')
        self.assertIn('Role', role.permissions)
        self.client.post(reverse('members:access_control'), {
            'role_slug': 'gym_owner', 'Member__view': 'on',
        })
        role.refresh_from_db()
        self.assertEqual(role.permissions.get('Role'), {'manage': True})
        self.assertEqual(role.permissions.get('UserRole'), {'manage': True})

    def test_access_control_save_is_audited_with_user(self):
        from members.models import AuditLog
        self.client.post(reverse('members:access_control'), {
            'role_slug': 'receptionist', 'Member__view': 'on', 'Member__delete': 'on',
        })
        row = AuditLog.objects.filter(model_name='Role', changed_by=self.owner).latest('pk')
        self.assertIn('Receptionist', row.reason)
        self.assertTrue(row.after_data['Member']['delete'])

    def test_member_plan_owner_untick_survives_ensure(self):
        role = Role.objects.get(name='Staff') if Role.objects.filter(name='Staff').exists() else None
        if role is None:
            ensure_default_roles(assign_users=False)
            role = Role.objects.get(name='Staff')
        perms = copy.deepcopy(role.permissions or {})
        plan = dict(perms.get('MemberPlan') or {})
        plan['generate'] = False
        plan['email'] = False
        perms['MemberPlan'] = plan
        role.permissions = perms
        role.save(update_fields=['permissions'])

        for _ in range(3):
            ensure_default_roles(assign_users=False)
        role.refresh_from_db()
        self.assertIs(role.permissions['MemberPlan'].get('generate'), False)
        self.assertIs(role.permissions['MemberPlan'].get('email'), False)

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
