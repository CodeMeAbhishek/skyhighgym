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
        self.assertFalse(user.is_active, 'login stays off until the owner activates it')
        self.assertFalse(user.is_superuser)

    def test_employee_create_staff_active_login_off(self):
        """New staff show up (trainer lists) but cannot sign in until Activate login."""
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'New Trainer',
                'phone': '9924593001',
                'email': 'newtrainer@skyhigh.test',
                'job_roles': [Employee.JOB_GENERAL_TRAINER],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': '',
                'notes': '',
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        emp = Employee.objects.get(email='newtrainer@skyhigh.test')
        self.assertTrue(emp.is_active)
        self.assertIsNotNone(emp.user_id)
        self.assertFalse(emp.user.is_active)
        self.assertContains(resp, 'Login is off')
        self.assertIn(emp, Employee.objects.filter(is_active=True).filter(Employee.trainer_q()))

    def test_employee_create_auto_login_no_mail_and_lists_credentials(self):
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'Sachin Pathare',
                'phone': '9924593159',
                'email': 'sachin1712@example.com',
                'job_roles': [Employee.JOB_BRANCH_MANAGER],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': 'PT',
                'notes': '',
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        emp = Employee.objects.get(email='sachin1712@example.com')
        self.assertIsNotNone(emp.user_id)
        self.assertTrue(emp.is_active)
        self.assertFalse(emp.user.is_active)
        self.assertTrue(emp.user.check_password('9924593159'))
        # Flash tells owner to hand credentials — no invite email sent.
        self.assertContains(resp, 'sachin1712@example.com')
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
        self.assertFalse(emp.user.is_active)

    def test_inactive_login_gets_clear_message_on_web(self):
        emp = Employee.objects.create(
            name='Locked Desk',
            phone='+919811100001',
            email='locked@skyhigh.test',
            job_role=Employee.JOB_FRONT_DESK,
            is_active=True,
        )
        ensure_employee_login(emp)
        resp = Client().post(
            reverse('custom_login'),
            {'username': 'locked@skyhigh.test', 'password': '9811100001'},
            follow=True,
        )
        self.assertContains(resp, 'login is turned off')
        self.assertFalse(resp.wsgi_request.user.is_authenticated)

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

    def test_login_toggle_only_changes_sign_in(self):
        """Activate / Deactivate login never touches staff record or Essl."""
        ensure_employee_login(self.staff)
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.user.is_active)

        resp = self.client.post(reverse('members:employee_toggle', args=[self.staff.pk]))
        self.assertEqual(resp.status_code, 302)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.user.is_active)
        self.assertTrue(self.staff.is_active)
        self.assertFalse(self.staff.is_device_blocked)

        resp = self.client.post(reverse('members:employee_toggle', args=[self.staff.pk]))
        self.assertEqual(resp.status_code, 302)
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.user.is_active)
        self.assertTrue(self.staff.is_active)
        self.assertFalse(self.staff.is_device_blocked)

    def test_login_toggle_ajax_reports_state(self):
        ensure_employee_login(self.staff)
        resp = self.client.post(
            reverse('members:employee_toggle', args=[self.staff.pk]),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.json()['login_active'], True)

    def test_login_toggle_without_login_changes_nothing(self):
        resp = self.client.post(reverse('members:employee_toggle', args=[self.staff.pk]), follow=True)
        self.assertContains(resp, 'Create login first')
        self.staff.refresh_from_db()
        self.assertIsNone(self.staff.user_id)
        self.assertTrue(self.staff.is_active)

    def test_activate_login_restores_legacy_inactive_staff(self):
        ensure_employee_login(self.staff)
        Employee.objects.filter(pk=self.staff.pk).update(is_active=False)
        self.client.post(reverse('members:employee_toggle', args=[self.staff.pk]))
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)
        self.assertTrue(self.staff.user.is_active)

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_delete_removes_staff_login_and_reader_entry(self):
        from members.models import Device, DeviceBioTemplate, DeviceCommandQueue, DevicePinUser

        dev = Device.objects.create(serial_number='TESTSNSTAFFDEL1', name='Main', is_active=True)
        ensure_employee_login(self.staff)
        self.staff.refresh_from_db()
        user_pk = self.staff.user_id
        DeviceBioTemplate.objects.create(device=dev, pin='9700001111', raw_line='Pin=9700001111\tTmp=x')
        DevicePinUser.objects.create(device=dev, pin='9700001111', name='Floor Staff')

        resp = self.client.post(reverse('members:employee_delete', args=[self.staff.pk]), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Employee.objects.filter(pk=self.staff.pk).exists())
        self.assertFalse(UserModel.objects.filter(pk=user_pk).exists())
        self.assertFalse(DeviceBioTemplate.objects.filter(pin='9700001111').exists())
        self.assertFalse(DevicePinUser.objects.filter(pin='9700001111').exists())
        self.assertTrue(
            DeviceCommandQueue.objects.filter(
                device=dev, cmd_body='DATA DELETE USERINFO PIN=9700001111'
            ).exists()
        )

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_delete_keeps_reader_entry_when_pin_is_a_member(self):
        from members.models import Device, DeviceBioTemplate, DeviceCommandQueue, Member

        dev = Device.objects.create(serial_number='TESTSNSTAFFDEL2', name='Main', is_active=True)
        Member.objects.create(reg_no='T900', name='Floor Staff', phone='+919700001111', client_id='9700001111')
        DeviceBioTemplate.objects.create(device=dev, pin='9700001111', raw_line='Pin=9700001111\tTmp=x')

        resp = self.client.post(reverse('members:employee_delete', args=[self.staff.pk]), follow=True)
        self.assertFalse(Employee.objects.filter(pk=self.staff.pk).exists())
        self.assertTrue(DeviceBioTemplate.objects.filter(pin='9700001111').exists())
        self.assertFalse(DeviceCommandQueue.objects.filter(device=dev).exists())
        self.assertContains(resp, 'also a gym member')

    def test_staff_changes_are_audited(self):
        from members.models import AuditLog

        def last():
            return AuditLog.objects.filter(model_name='Employee').order_by('-pk').first()

        self.client.post(
            reverse('members:employee_edit', args=[self.staff.pk]),
            {
                'name': 'Floor Staff',
                'phone': '9700001111',
                'email': 'floor@skyhigh.test',
                'job_roles': [Employee.JOB_BRANCH_MANAGER],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': '',
                'notes': '',
            },
        )
        row = last()
        self.assertEqual(row.action, 'UPDATE')
        self.assertEqual(row.object_id, str(self.staff.pk))
        self.assertEqual(row.changed_by, self.admin)
        self.assertEqual(row.after_data['job_roles'], [Employee.JOB_BRANCH_MANAGER])
        self.assertNotEqual(row.before_data['job_roles'], row.after_data['job_roles'])

        ensure_employee_login(self.staff)
        self.client.post(reverse('members:employee_toggle', args=[self.staff.pk]))
        row = last()
        self.assertFalse(row.before_data['login_active'])
        self.assertTrue(row.after_data['login_active'])

        self.client.post(reverse('members:employee_device_action', args=[self.staff.pk]), {'action': 'BLOCK'})
        row = last()
        self.assertTrue(row.after_data['is_device_blocked'])
        self.assertIn('Essl', row.reason)

        pk = self.staff.pk
        self.client.post(reverse('members:employee_delete', args=[pk]))
        row = last()
        self.assertEqual(row.action, 'DELETE')
        self.assertEqual(row.object_id, str(pk))
        self.assertEqual(row.before_data['name'], 'Floor Staff')
        self.assertIsNone(row.after_data)

    def test_staff_create_is_audited(self):
        from members.models import AuditLog

        self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'Audit New',
                'phone': '9700003333',
                'email': 'auditnew@skyhigh.test',
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': '',
                'notes': '',
            },
        )
        emp = Employee.objects.get(email='auditnew@skyhigh.test')
        row = AuditLog.objects.filter(model_name='Employee', object_id=str(emp.pk), action='CREATE').get()
        self.assertEqual(row.after_data['job_roles'], [Employee.JOB_FRONT_DESK])
        self.assertFalse(row.after_data['login_active'])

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
        ensure_employee_login(self.staff)
        resp = self.client.get(reverse('members:employee_list'))
        self.assertContains(resp, 'Activate login')
        self.assertContains(resp, 'Login off')
        self.assertContains(resp, 'Delete')
        self.assertContains(resp, 'Add to Essl')
        self.assertContains(resp, 'Block from Essl')
        self.assertContains(resp, 'UnBlock from Essl')
        self.assertContains(resp, 'Gym Owner')
