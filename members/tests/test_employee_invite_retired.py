"""Desk-era invite URLs must not email, auto-activate, or duplicate users."""

import secrets

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.enhanced_permissions import seed_job_role_roles
from members.models import Employee, EmployeeInvite, Role, UserRole
from members.utils.employee_login import ensure_employee_login


User = get_user_model()

INVITE_RETIRED_HINT = '10-digit mobile'


@override_settings(
    SECURE_SSL_REDIRECT=False,
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
)
class EmployeeInviteRetiredTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        self.admin = User.objects.create_superuser('inv_admin', 'inv_admin@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)

    def _pending_invite(self, *, with_user=False, staff_active=False):
        emp = Employee.objects.create(
            name='Legacy Invite Staff',
            phone='+919876543210',
            email='legacy@skyhigh.test',
            job_role=Employee.JOB_FRONT_DESK,
            is_active=staff_active,
        )
        if with_user:
            user = User.objects.create_user(
                username='legacy@skyhigh.test',
                email='legacy@skyhigh.test',
                password='9876543210',
                is_staff=True,
                is_active=staff_active,
            )
            emp.user = user
            emp.save(update_fields=['user', 'updated_at'])
        invite = EmployeeInvite.objects.create(
            employee=emp,
            token=secrets.token_urlsafe(32),
            login_email='legacy@skyhigh.test',
            status=EmployeeInvite.PENDING,
            created_by=self.admin,
        )
        return emp, invite

    def test_resend_invite_does_not_send_mail(self):
        emp, invite = self._pending_invite()
        mail.outbox.clear()
        resp = self.client.post(reverse('members:employee_resend_invite', args=[emp.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(len(mail.outbox), 0)
        follow = self.client.get(resp.url)
        self.assertContains(follow, INVITE_RETIRED_HINT, status_code=200)

    def test_resend_invite_ajax_returns_410(self):
        emp, _invite = self._pending_invite()
        resp = self.client.post(
            reverse('members:employee_resend_invite', args=[emp.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 410)
        data = resp.json()
        self.assertFalse(data.get('ok', True))
        self.assertIn('mobile', data.get('error', '').lower())

    def test_accept_invite_retired_does_not_activate_or_create_user(self):
        emp, invite = self._pending_invite(with_user=False, staff_active=False)
        resp = self.client.get(reverse('members:employee_accept_invite', args=[invite.token]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, INVITE_RETIRED_HINT)
        emp.refresh_from_db()
        invite.refresh_from_db()
        self.assertFalse(emp.is_active)
        self.assertIsNone(emp.user_id)
        self.assertEqual(invite.status, EmployeeInvite.EXPIRED)

    def test_accept_invite_post_does_not_second_user_when_login_exists(self):
        emp, invite = self._pending_invite(with_user=True, staff_active=False)
        before_users = User.objects.count()
        resp = self.client.post(
            reverse('members:employee_accept_invite', args=[invite.token]),
            {'password': 'longpassword1', 'password2': 'longpassword1'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(User.objects.count(), before_users)
        emp.refresh_from_db()
        self.assertFalse(emp.is_active)
        self.assertFalse(emp.user.is_active)

    def test_activate_assigns_rbac_role(self):
        emp = Employee.objects.create(
            name='Activate RBAC',
            phone='+919111122233',
            email='activaterbac@skyhigh.test',
            job_role=Employee.JOB_FRONT_DESK,
            is_active=False,
        )
        user = User.objects.create_user(
            username='activaterbac@skyhigh.test',
            email='activaterbac@skyhigh.test',
            password='9111122233',
            is_staff=True,
            is_active=False,
        )
        emp.user = user
        emp.save(update_fields=['user', 'updated_at'])
        UserRole.objects.filter(user=user).delete()

        resp = self.client.post(reverse('members:employee_toggle', args=[emp.pk]))
        self.assertEqual(resp.status_code, 302)
        emp.refresh_from_db()
        self.assertTrue(emp.is_active)
        role = Role.objects.get(name='Front Desk')
        self.assertTrue(UserRole.objects.filter(user=user, role=role).exists())

    def test_edit_phone_updates_login_password(self):
        emp = Employee.objects.create(
            name='Phone Sync',
            phone='+919900001111',
            email='phonesync@skyhigh.test',
            job_role=Employee.JOB_FRONT_DESK,
            is_active=True,
        )
        ensure_employee_login(emp)
        emp.refresh_from_db()
        self.assertTrue(emp.user.check_password('9900001111'))

        resp = self.client.post(
            reverse('members:employee_edit', args=[emp.pk]),
            {
                'name': 'Phone Sync',
                'phone': '9911223344',
                'email': 'phonesync@skyhigh.test',
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': '',
                'is_active': 'on',
                'notes': '',
            },
        )
        self.assertEqual(resp.status_code, 302)
        emp.refresh_from_db()
        self.assertTrue(emp.user.check_password('9911223344'))
        self.assertFalse(emp.user.check_password('9900001111'))

    def test_edit_owner_phone_does_not_change_owner_password(self):
        owner = User.objects.create_superuser(
            'owner_login', 'owner.login@skyhigh.test', 'OwnerSecret99'
        )
        emp = Employee.objects.create(
            name='Gym Owner',
            phone='+919900003333',
            email='owner.login@skyhigh.test',
            job_role=Employee.JOB_GYM_OWNER,
            is_active=True,
            user=owner,
        )
        resp = self.client.post(
            reverse('members:employee_edit', args=[emp.pk]),
            {
                'name': 'Gym Owner',
                'phone': '9900004444',
                'email': 'owner.login@skyhigh.test',
                'job_roles': [Employee.JOB_GYM_OWNER],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': '',
                'notes': '',
            },
        )
        self.assertEqual(resp.status_code, 302)
        owner.refresh_from_db()
        emp.refresh_from_db()
        self.assertEqual(emp.phone[-10:], '9900004444')
        self.assertTrue(owner.check_password('OwnerSecret99'))
        self.assertFalse(owner.check_password('9900004444'))
        self.assertFalse(owner.check_password('9900003333'))
