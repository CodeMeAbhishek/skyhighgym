"""Employee Type Full Time / Shift Time (GymOWl parity)."""

from datetime import time

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.forms import EmployeeForm
from members.models import Employee


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class EmployeeTypeShiftTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('etype_admin', 'et@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)

    def test_shift_time_requires_shift1(self):
        form = EmployeeForm(
            data={
                'name': 'Shift Staff',
                'phone': '9876500099',
                'email': 'shift@test.com',
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_SHIFT_TIME,
                'is_active': True,
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn('shift1_in_time', form.errors)

    def test_shift_time_saves_windows(self):
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'Shift Staff',
                'phone': '9876500098',
                'email': 'shift98@test.com',
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_SHIFT_TIME,
                'shift1_in_time': '06:00',
                'shift1_out_time': '11:15',
                'shift2_in_time': '16:00',
                'shift2_out_time': '20:00',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        emp = Employee.objects.get(email='shift98@test.com')
        self.assertEqual(emp.employee_type, Employee.EMPLOYEE_TYPE_SHIFT_TIME)
        self.assertEqual(emp.shift1_in_time, time(6, 0))
        self.assertEqual(emp.shift1_out_time, time(11, 15))
        self.assertTrue(emp.is_shift_time)
        self.assertEqual(emp.expected_shift_minutes(), 555)  # 06:00–11:15 + 16:00–20:00

    def test_full_time_clears_shift_windows(self):
        emp = Employee.objects.create(
            name='Was Shift',
            phone='+919876500097',
            email='was@test.com',
            job_role=Employee.JOB_FRONT_DESK,
            job_roles=[Employee.JOB_FRONT_DESK],
            employee_type=Employee.EMPLOYEE_TYPE_SHIFT_TIME,
            shift1_in_time=time(6, 0),
            shift1_out_time=time(14, 0),
        )
        resp = self.client.post(
            reverse('members:employee_edit', args=[emp.pk]),
            {
                'name': emp.name,
                'phone': '9876500097',
                'email': emp.email,
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'shift1_in_time': '06:00',
                'shift1_out_time': '14:00',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        emp.refresh_from_db()
        self.assertEqual(emp.employee_type, Employee.EMPLOYEE_TYPE_FULL_TIME)
        self.assertIsNone(emp.shift1_in_time)
        self.assertIsNone(emp.shift1_out_time)
        self.assertIsNone(emp.expected_shift_minutes())

    def test_list_and_attendance_show_type(self):
        Employee.objects.create(
            name='FT Staff',
            phone='+919876500096',
            email='ft@test.com',
            job_role=Employee.JOB_FRONT_DESK,
            job_roles=[Employee.JOB_FRONT_DESK],
            employee_type=Employee.EMPLOYEE_TYPE_FULL_TIME,
        )
        list_resp = self.client.get(reverse('members:employee_list'))
        self.assertContains(list_resp, 'Full Time')
        att = self.client.get(reverse('members:staff_shift_list'))
        self.assertEqual(att.status_code, 200)
        self.assertContains(att, 'Employee Attendance')
        self.assertContains(att, 'Full Time')
