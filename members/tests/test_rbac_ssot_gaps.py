"""RBAC SSOT: no Member.view fallbacks; JSON beats PermissionMatrix; desk verbs."""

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
from members.models import Employee, PermissionMatrix, Role, UserRole

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class RbacSsotGapTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))
        self.user = User.objects.create_user(
            username='sachin_rbac',
            email='sachin_rbac@skyhigh.test',
            password='x',
            is_staff=True,
        )
        self.emp = Employee.objects.create(
            name='Sachin RBAC',
            phone='+919999000001',
            email='sachin_rbac@skyhigh.test',
            job_roles=[
                Employee.JOB_RECEPTIONIST,
                Employee.JOB_SALES_CONSULTANT,
                Employee.JOB_PERSONAL_TRAINER,
            ],
            user=self.user,
        )
        assign_role_for_employee(self.emp)
        if hasattr(self.user, '_vfg_perm_cache'):
            del self.user._vfg_perm_cache
        self.client = Client()
        self.client.force_login(self.user)

    def test_employee_expense_denied_despite_member_view(self):
        self.assertTrue(has_model_permission(self.user, 'Member', 'view'))
        self.assertFalse(has_model_permission(self.user, 'Employee', 'view'))
        self.assertFalse(has_model_permission(self.user, 'Expense', 'view'))
        self.assertEqual(self.client.get(reverse('members:employee_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('members:expense_list')).status_code, 403)

    def test_desk_features_allowed(self):
        self.assertTrue(has_model_permission(self.user, 'Member', 'renew'))
        self.assertTrue(has_model_permission(self.user, 'MemberMembership', 'add'))
        self.assertTrue(has_model_permission(self.user, 'MemberMembership', 'upgrade'))
        self.assertTrue(has_model_permission(self.user, 'PaymentHistory', 'collect_dues'))
        self.assertTrue(has_model_permission(self.user, 'Lead', 'sale'))
        self.assertTrue(has_model_permission(self.user, 'Lead', 'schedule_followup'))
        self.assertTrue(has_model_permission(self.user, 'MemberPlan', 'change'))
        self.assertTrue(has_model_permission(self.user, 'AttendanceRecord', 'view'))
        self.assertFalse(has_model_permission(self.user, 'MemberMembership', 'freeze'))
        self.assertFalse(has_model_permission(self.user, 'PaymentHistory', 'discount'))

    def test_json_blocks_stale_permission_matrix(self):
        role = Role.objects.get(name='Sales Consultant')
        matrix, _ = PermissionMatrix.objects.get_or_create(
            role=role, model_name='Employee',
        )
        matrix.can_view = True
        matrix.save()
        if hasattr(self.user, '_vfg_perm_cache'):
            del self.user._vfg_perm_cache
        # JSON has Employee.view False — matrix True must not win
        self.assertFalse(has_model_permission(self.user, 'Employee', 'view'))

    def test_personal_trainer_can_view_shifts_not_employees(self):
        # Drop sales/receptionist; keep PT only
        UserRole.objects.filter(user=self.user).delete()
        self.emp.job_roles = [Employee.JOB_PERSONAL_TRAINER]
        self.emp.save()
        assign_role_for_employee(self.emp)
        if hasattr(self.user, '_vfg_perm_cache'):
            del self.user._vfg_perm_cache
        self.assertTrue(has_model_permission(self.user, 'StaffShift', 'view'))
        self.assertFalse(has_model_permission(self.user, 'Employee', 'view'))
        self.assertEqual(self.client.get(reverse('members:staff_shift_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('members:employee_list')).status_code, 403)

    def test_employee_view_does_not_unlock_attendance_without_staffshift(self):
        """Access Control: StaffShift.view off must hide Employee Attendance even with Employee.view."""
        UserRole.objects.filter(user=self.user).delete()
        role = Role.objects.get(name='Branch Manager')
        perms = dict(role.permissions or {})
        emp = dict(perms.get('Employee') or {})
        emp['view'] = True
        perms['Employee'] = emp
        shifts = dict(perms.get('StaffShift') or {})
        shifts['view'] = False
        shifts['add'] = False
        shifts['change'] = False
        perms['StaffShift'] = shifts
        role.permissions = perms
        role.save(update_fields=['permissions'])
        UserRole.objects.create(user=self.user, role=role, is_active=True)
        if hasattr(self.user, '_vfg_perm_cache'):
            del self.user._vfg_perm_cache

        self.assertTrue(has_model_permission(self.user, 'Employee', 'view'))
        self.assertFalse(has_model_permission(self.user, 'StaffShift', 'view'))
        self.assertEqual(self.client.get(reverse('members:employee_list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('members:staff_shift_list')).status_code, 403)
        page = self.client.get(reverse('members:employee_list'))
        self.assertNotContains(page, 'Employee Attendance')
        self.assertEqual(
            self.client.get(reverse('members:staff_attendance_single')).status_code,
            403,
        )

    def test_ensure_default_roles_does_not_readd_staff(self):
        """Generic Staff must not OR-union with job roles (leaks freeze/discount)."""
        from members.enhanced_permissions import ensure_default_roles
        from members.models import UserProfile

        UserProfile.objects.update_or_create(
            user=self.user,
            defaults={'account_type': UserProfile.ACCOUNT_STAFF},
        )
        UserRole.objects.get_or_create(
            user=self.user,
            role=Role.objects.get(name='Staff'),
            defaults={'is_active': True},
        )
        ensure_default_roles(assign_users=True)
        names = set(
            UserRole.objects.filter(user=self.user, is_active=True)
            .values_list('role__name', flat=True)
        )
        self.assertNotIn('Staff', names)
        self.assertEqual(
            names,
            {'Receptionist', 'Sales Consultant', 'Personal Trainer'},
        )
        if hasattr(self.user, '_vfg_perm_cache'):
            del self.user._vfg_perm_cache
        self.assertFalse(has_model_permission(self.user, 'MemberMembership', 'freeze'))
        self.assertFalse(has_model_permission(self.user, 'PaymentHistory', 'discount'))
