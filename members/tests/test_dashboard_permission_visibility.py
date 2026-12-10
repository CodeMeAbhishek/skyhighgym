"""Dashboard sections and links appear only with the matching Access Control permission."""

import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.enhanced_permissions import assign_role_to_user, seed_job_role_roles
from members.models import Member, MemberMembership

User = get_user_model()

ROLES = ['Housekeeping', 'General Trainer', 'Personal Trainer', 'Diet Consultant',
         'Receptionist', 'Sales Consultant', 'Front Desk', 'Branch Manager']


@override_settings(SECURE_SSL_REDIRECT=False)
class DashboardPermissionVisibilityTests(TestCase):
    def setUp(self):
        cache.clear()
        seed_job_role_roles()
        today = timezone.localdate()
        self.member = Member.objects.create(
            reg_no='DPV1', name='Visible Check Member', phone='+919811112222', email='dpv@example.com',
        )
        MemberMembership.objects.create(
            member=self.member, membership_type='Gym', program_type='GP', plan='Monthly',
            start_date=today - timedelta(days=27), end_date=today + timedelta(days=2),
            status=MemberMembership.STATUS_ACTIVE,
        )

    def _client(self, role):
        user = User.objects.create_user(f'dpv_{role[:6]}', f'dpv_{role[:6]}@example.com', 'x', is_staff=True)
        assign_role_to_user(user, role)
        c = Client()
        c.force_login(user)
        return c

    def _dash(self, role):
        c = self._client(role)
        resp = c.get(reverse('dashboard'))
        self.assertEqual(resp.status_code, 200)
        return c, resp.content.decode()

    def test_housekeeping_sees_no_member_or_money_data(self):
        _, html = self._dash('Housekeeping')
        for text in ('Total Sales', 'Balance Payment', 'Recent Payments', 'Follow Ups (',
                     'Enquiry Overview', 'Visible Check Member', '9811112222', 'Recent Memberships',
                     'Search &amp; Create New Sales'):
            self.assertNotIn(text, html, text)
        self.assertIn('Attendance', html)

    def test_trainer_sees_members_but_no_money_or_enquiry(self):
        _, html = self._dash('Personal Trainer')
        self.assertIn('Recent Memberships', html)
        for text in ('Total Sales', 'Total PT Sales', 'Balance Payment', 'Recent Payments',
                     'Enquiry Overview', 'Lead Types', reverse('crm:follow_up_queue'),
                     reverse('members:report_sales')):
            self.assertNotIn(text, html, text)

    def test_receptionist_sees_sales_and_follow_ups(self):
        _, html = self._dash('Receptionist')
        for text in ('Total Sales', 'Recent Payments', 'Follow Ups (', 'Enquiry Overview'):
            self.assertIn(text, html, text)

    def test_no_dashboard_or_header_link_leads_to_forbidden(self):
        problems = []
        for role in ROLES:
            c, html = self._dash(role)
            for link in sorted(set(re.findall(r'href="(/[^"#?]*)', html))):
                if link.startswith(('/static', '/media')) or 'logout' in link:
                    continue
                if c.get(link).status_code == 403:
                    problems.append(f'{role}: {link}')
        self.assertEqual(problems, [])

    def test_member_view_only_role_member_list_has_no_forbidden_links(self):
        from members.models import Role

        Role.objects.create(name='DPV Members Only', permissions={
            'Member': {'view': True},
            'Lead': {'view': False, 'add': False},
            'PaymentHistory': {'view': False},
            'AttendanceRecord': {'view': False},
        })
        c = self._client('DPV Members Only')
        problems = []
        for page in ('members:member_list', 'members:renewal_members', 'members:expired_members',
                     'members:incomplete_info_members'):
            resp = c.get(reverse(page))
            self.assertEqual(resp.status_code, 200, page)
            html = resp.content.decode().replace('&amp;', '&')
            for link in sorted(set(re.findall(r'href="(/[^"#]*)', html))):
                if link.startswith(('/static', '/media')) or re.search(r'logout|send|delete', link):
                    continue
                if c.get(link).status_code == 403:
                    problems.append(f'{page}: {link}')
        self.assertEqual(sorted(set(problems)), [])
