"""Phase 5: employees, trainer assignment, staff shifts."""

from datetime import date, time, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.models import Employee, Member, MemberMembership, StaffShift


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class Phase5StaffTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser('staff_admin', 's@b.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)

        self.trainer = Employee.objects.create(
            name='Coach Ravi',
            phone='9876501234',
            job_role=Employee.JOB_TRAINER,
            activities='PT',
            is_active=True,
        )
        self.member = Member.objects.create(
            reg_no='S1',
            name='Trainee Member',
            phone='+919900055566',
        )
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='PP',
            plan='Monthly',
            start_date=date.today() - timedelta(days=1),
            end_date=date.today() + timedelta(days=30),
            assigned_trainer=self.trainer,
        )

    def test_employee_list(self):
        resp = self.client.get(reverse('members:employee_list'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Coach Ravi')
        self.assertContains(resp, 'Trainer')

    def test_employee_create(self):
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'Desk Meera',
                'phone': '9000011111',
                'email': 'desk.meera@skyhigh.test',
                'job_roles': [Employee.JOB_FRONT_DESK],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': '',
                'is_active': 'on',
                'notes': '',
            },
        )
        self.assertEqual(resp.status_code, 302)
        emp = Employee.objects.get(name='Desk Meera', job_role=Employee.JOB_FRONT_DESK)
        self.assertEqual(emp.get_job_role_slugs(), [Employee.JOB_FRONT_DESK])
        self.assertIsNotNone(emp.user_id)
        self.assertTrue(emp.user.check_password('9000011111'))

    def test_member_detail_shows_trainer(self):
        resp = self.client.get(reverse('members:member_detail', args=[self.member.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Coach Ravi')

    def test_staff_shift_create_and_duration(self):
        resp = self.client.post(
            reverse('members:staff_shift_add'),
            {
                'employee': self.trainer.pk,
                'work_date': date.today().isoformat(),
                'start_time': '09:00',
                'end_time': '13:00',
                'notes': 'Morning floor',
            },
        )
        self.assertEqual(resp.status_code, 302)
        shift = StaffShift.objects.get(employee=self.trainer)
        self.assertEqual(shift.duration_minutes, 240)
        self.assertEqual(shift.duration_label, '4h')

        list_resp = self.client.get(reverse('members:staff_shift_list'))
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, 'Coach Ravi')
        self.assertContains(list_resp, '4h')
