"""Staff login = email + mobile password; Essl push/block/unblock (non-owners)."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import Employee, GymProfileSettings
from members.utils.employee_device_access import (
    block_employee_from_readers,
    push_employee_to_readers,
)
from members.utils.employee_login import (
    employee_password_from_phone,
    ensure_employee_login,
)


UserModel = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False, DEVICE_COMMANDS_LIVE=False)
class EmployeeLoginTests(TestCase):
    def setUp(self):
        self.admin = UserModel.objects.create_superuser('emp_admin', 'admin@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.save(update_fields=['allow_push_fingerprint'])

    def test_password_is_ten_digit_mobile(self):
        self.assertEqual(employee_password_from_phone('+919876543210'), '9876543210')
        self.assertEqual(employee_password_from_phone('9876543210'), '9876543210')

    def test_ensure_employee_login_links_user_and_authenticates(self):
        emp = Employee.objects.create(
            name='Desk Meera',
            phone='+919000011111',
            email='meera@skyhigh.test',
            job_role=Employee.JOB_FRONT_DESK,
            is_active=True,
        )
        user = ensure_employee_login(emp)
        emp.refresh_from_db()
        self.assertEqual(emp.user_id, user.pk)
        self.assertEqual(user.email, 'meera@skyhigh.test')
        self.assertTrue(user.check_password('9000011111'))
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_active)
        self.assertFalse(user.is_superuser)

    def test_ensure_employee_login_inactive_when_staff_inactive(self):
        emp = Employee.objects.create(
            name='Pending Staff',
            phone='+919000022222',
            email='pending@skyhigh.test',
            job_role=Employee.JOB_FRONT_DESK,
            is_active=False,
        )
        user = ensure_employee_login(emp)
        self.assertFalse(user.is_active)
        self.assertTrue(user.check_password('9000022222'))

    def test_employee_create_defaults_inactive_login(self):
        """New staff email login cannot sign in until owner Activates."""
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'New Desk',
                'phone': '9924593001',
                'email': 'newdesk@skyhigh.test',
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': '',
                # is_active omitted → inactive by default
                'notes': '',
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        emp = Employee.objects.get(email='newdesk@skyhigh.test')
        self.assertFalse(emp.is_active)
        self.assertIsNotNone(emp.user_id)
        self.assertFalse(emp.user.is_active)
        self.assertContains(resp, 'inactive')

    def test_employee_create_auto_login_no_mail_and_lists_credentials(self):
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'Sachin Pathare',
                'phone': '9924593159',
                'email': 'sachin1712@gmail.com',
                'job_roles': [Employee.JOB_BRANCH_MANAGER],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': 'PT',
                'is_active': 'on',
                'notes': '',
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        emp = Employee.objects.get(email='sachin1712@gmail.com')
        self.assertIsNotNone(emp.user_id)
        self.assertTrue(emp.is_active)
        self.assertTrue(emp.user.is_active)
        self.assertTrue(emp.user.check_password('9924593159'))
        # Flash tells owner to hand credentials — no invite email sent.
        self.assertContains(resp, 'sachin1712@gmail.com')
        self.assertContains(resp, '9924593159')
        self.assertContains(resp, 'no email')

    def test_create_login_for_existing_staff(self):
        emp = Employee.objects.create(
            name='Trainer A',
            phone='+919811122233',
            email='trainer.a@skyhigh.test',
            job_role=Employee.JOB_TRAINER,
            is_active=True,
        )
        resp = self.client.post(reverse('members:employee_create_login', args=[emp.pk]))
        self.assertEqual(resp.status_code, 302)
        emp.refresh_from_db()
        self.assertIsNotNone(emp.user_id)
        self.assertTrue(emp.user.check_password('9811122233'))
        self.assertTrue(emp.user.is_active)

    def test_create_requires_email_and_phone(self):
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'No Contact',
                'phone': '',
                'email': '',
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Employee.objects.filter(name='No Contact').exists())


@override_settings(SECURE_SSL_REDIRECT=False, DEVICE_COMMANDS_LIVE=False)
class EmployeeDeviceAccessTests(TestCase):
    def setUp(self):
        self.admin = UserModel.objects.create_superuser('emp_dev_admin', 'adev@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.save(update_fields=['allow_push_fingerprint'])
        self.staff = Employee.objects.create(
            name='Floor Staff',
            phone='+919700001111',
            email='floor@skyhigh.test',
            job_role=Employee.JOB_TRAINER,
            is_active=True,
        )
        self.owner = Employee.objects.create(
            name='Gym Owner',
            phone='+919700002222',
            email='owner@skyhigh.test',
            job_role=Employee.JOB_GYM_OWNER,
            is_active=True,
        )

    def test_block_and_unblock_sets_flag(self):
        block_employee_from_readers(self.staff)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_device_blocked)

        push_employee_to_readers(self.staff, include_biodata=False)
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_device_blocked)

    def test_device_action_block_via_post(self):
        resp = self.client.post(
            reverse('members:employee_device_action', args=[self.staff.pk]),
            {'action': 'BLOCK'},
        )
        self.assertEqual(resp.status_code, 302)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_device_blocked)

    def test_deactivate_blocks_and_activate_restores_essl(self):
        from members.utils.employee_login import ensure_employee_login
        ensure_employee_login(self.staff)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.user.is_active)

        self.assertTrue(self.staff.is_active)
        resp = self.client.post(reverse('members:employee_toggle', args=[self.staff.pk]))
        self.assertEqual(resp.status_code, 302)
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)
        self.assertTrue(self.staff.is_device_blocked)
        self.assertFalse(self.staff.user.is_active)

        resp = self.client.post(reverse('members:employee_toggle', args=[self.staff.pk]))
        self.assertEqual(resp.status_code, 302)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)
        self.assertFalse(self.staff.is_device_blocked)
        self.assertTrue(self.staff.user.is_active)

    def test_owner_cannot_be_blocked_via_ui(self):
        resp = self.client.post(
            reverse('members:employee_device_action', args=[self.owner.pk]),
            {'action': 'BLOCK'},
        )
        self.assertEqual(resp.status_code, 403)
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_device_blocked)

    def test_list_shows_kebab_actions_and_essl_for_non_owner(self):
        resp = self.client.get(reverse('members:employee_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'fa-ellipsis-v')
        self.assertContains(resp, 'More actions for Floor Staff')
        self.assertContains(resp, 'Deactivate')
        self.assertContains(resp, 'Delete')
        self.assertContains(resp, 'Add to Essl')
        self.assertContains(resp, 'Block from Essl')
        self.assertContains(resp, 'UnBlock from Essl')
        self.assertContains(resp, 'Gym Owner')
