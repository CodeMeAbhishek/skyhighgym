"""CRM lead / follow-up file exports — owners/developers + owner OTP only."""

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.models import Employee


User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class CrmOwnerExportGateTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))
        self.client = Client()
        self.staff = User.objects.create_user(
            'crm_export_staff',
            email='crm_export_staff@test.com',
            password='pass',
            is_staff=True,
        )
        emp = Employee.objects.create(
            name='CRM Export Staff',
            phone='+919911100099',
            email='crm_export_staff@test.com',
            job_roles=[Employee.JOB_SALES_CONSULTANT],
            user=self.staff,
        )
        assign_role_for_employee(emp)
        self.owner = User.objects.create_superuser(
            'crm_export_owner', 'crm_export_owner@test.com', 'pass',
        )

    def test_staff_cannot_export_leads_or_followups(self):
        self.client.force_login(self.staff)
        for name in ('crm:lead_export', 'crm:follow_up_export'):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 403, name)

        leads = self.client.get(reverse('crm:lead_list'))
        self.assertEqual(leads.status_code, 200)
        self.assertNotContains(leads, '/crm/export/')
        followups = self.client.get(reverse('crm:follow_up_queue'))
        self.assertEqual(followups.status_code, 200)
        self.assertNotContains(followups, '/crm/follow-ups/export/')

    def test_owner_export_redirects_to_otp(self):
        self.client.force_login(self.owner)
        resp = self.client.get(reverse('crm:lead_export'))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('/reports/export-otp/', resp.url)
