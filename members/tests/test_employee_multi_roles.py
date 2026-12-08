"""Staff can be assigned multiple job roles."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    has_model_permission,
    seed_job_role_roles,
)
from members.models import Employee, Role, UserRole


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class EmployeeMultiRoleTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        self.admin = User.objects.create_superuser('role_admin', 'ra@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.admin)

    def test_normalize_and_primary_prefers_owner(self):
        roles = Employee.normalize_job_roles(
            [Employee.JOB_GENERAL_TRAINER, Employee.JOB_FRONT_DESK, Employee.JOB_GYM_OWNER]
        )
        self.assertEqual(
            roles,
            [Employee.JOB_GYM_OWNER, Employee.JOB_FRONT_DESK, Employee.JOB_GENERAL_TRAINER],
        )
        self.assertEqual(Employee.primary_job_role(roles), Employee.JOB_GYM_OWNER)

    def test_create_with_multiple_roles(self):
        resp = self.client.post(
            reverse('members:employee_add'),
            {
                'name': 'Multi Role Staff',
                'phone': '9876500001',
                'email': 'multi@skyhigh.test',
                'job_roles': [Employee.JOB_FRONT_DESK, Employee.JOB_PERSONAL_TRAINER],
                'employee_type': Employee.EMPLOYEE_TYPE_FULL_TIME,
                'activities': 'PT',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp.status_code, 302)
        emp = Employee.objects.get(email='multi@skyhigh.test')
        self.assertEqual(
            emp.get_job_role_slugs(),
            [Employee.JOB_FRONT_DESK, Employee.JOB_PERSONAL_TRAINER],
        )
        self.assertEqual(emp.job_role, Employee.JOB_FRONT_DESK)
        self.assertTrue(emp.is_trainer)
        self.assertTrue(Employee.objects.filter(Employee.trainer_q(), pk=emp.pk).exists())
        self.assertContains(
            self.client.get(reverse('members:employee_list')),
            'Front Desk, Personal Trainer',
        )

    def test_assign_role_for_employee_unions_rbac(self):
        emp = Employee.objects.create(
            name='Dual',
            phone='+919876500002',
            email='dual@skyhigh.test',
            job_role=Employee.JOB_FRONT_DESK,
            job_roles=[Employee.JOB_FRONT_DESK, Employee.JOB_PERSONAL_TRAINER],
        )
        user = User.objects.create_user(
            username='dualstaff',
            email='dual@skyhigh.test',
            password='x',
            is_staff=True,
        )
        emp.user = user
        emp.save(update_fields=['user', 'updated_at'])
        assign_role_for_employee(emp)
        names = set(
            UserRole.objects.filter(user=user).values_list('role__name', flat=True)
        )
        self.assertIn('Front Desk', names)
        self.assertIn('Personal Trainer', names)

    def test_sales_consultant_role_seeded_and_assigned(self):
        """GymOWl Sales consultant maps to SHG Sales Consultant RBAC role."""
        self.assertTrue(Role.objects.filter(name='Sales Consultant').exists())
        emp = Employee.objects.create(
            name='Sales Desk',
            phone='+919876500003',
            email='salesdesk@skyhigh.test',
            job_roles=[
                Employee.JOB_RECEPTIONIST,
                Employee.JOB_SALES_CONSULTANT,
                Employee.JOB_PERSONAL_TRAINER,
            ],
        )
        user = User.objects.create_user(
            username='salesdesk',
            email='salesdesk@skyhigh.test',
            password='x',
            is_staff=True,
        )
        emp.user = user
        emp.save()
        assign_role_for_employee(emp)
        names = set(
            UserRole.objects.filter(user=user).values_list('role__name', flat=True)
        )
        self.assertEqual(
            names,
            {'Receptionist', 'Sales Consultant', 'Personal Trainer'},
        )
        self.assertEqual(emp.job_role, Employee.JOB_SALES_CONSULTANT)
        force_sync_job_role_permissions()
        # SHG presets kept + GymOWl grants; union still desk-sales capable.
        recv = Role.objects.get(name='Receptionist').permissions or {}
        self.assertTrue(recv.get('Member', {}).get('view'))
        self.assertTrue(recv.get('Member', {}).get('renew'))  # SHG desk, not dropped
        self.assertTrue(recv.get('PaymentHistory', {}).get('collect_dues'))
        pt = Role.objects.get(name='Personal Trainer').permissions or {}
        self.assertTrue(pt.get('AttendanceRecord', {}).get('view'))
        self.assertTrue(pt.get('MemberReportCard', {}).get('add'))  # SHG PT kept
        if hasattr(user, '_vfg_perm_cache'):
            del user._vfg_perm_cache
        self.assertTrue(has_model_permission(user, 'Member', 'renew'))
        self.assertTrue(has_model_permission(user, 'AttendanceRecord', 'view'))
        self.assertTrue(has_model_permission(user, 'MemberReportCard', 'add'))
        self.assertFalse(has_model_permission(user, 'MemberMembership', 'freeze'))
        self.assertFalse(has_model_permission(user, 'Employee', 'view'))

        emp.job_roles = [Employee.JOB_HOUSEKEEPING]
        emp.save()
        assign_role_for_employee(emp)
        names = set(
            UserRole.objects.filter(user=user).values_list('role__name', flat=True)
        )
        self.assertEqual(names, {'Housekeeping'})
        self.assertTrue(Role.objects.filter(name='Housekeeping').exists())
