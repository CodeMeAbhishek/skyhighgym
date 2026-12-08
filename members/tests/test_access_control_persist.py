"""Owner Access Control edits must survive migrate / ensure_default_roles."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.enhanced_permissions import (
    _GYMOWL_SYNCED_JOB_ROLES,
    _JOB_ROLE_PERMISSIONS,
    ensure_default_roles,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.models import Role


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
