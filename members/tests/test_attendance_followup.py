"""Attendance Need follow-up board — Config days SSOT + Leaders-style irregular UI."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    AttendanceRecord,
    GymProfileSettings,
    Member,
    MemberMembership,
    MembershipPackage,
)

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class AttendanceFollowupTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser(
            'fu_owner', 'fu_owner@skyhigh.test', 'pass'
        )
        self.client = Client()
        self.client.force_login(self.owner)
        self.today = timezone.localdate()
        self.profile = GymProfileSettings.load()
        self.profile.attendance_followup_days = 7
        self.profile.save(update_fields=['attendance_followup_days', 'updated_at'])
        self.pkg = MembershipPackage.objects.create(
            name='FU Pkg',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            is_active=True,
        )

    def _active(self, name, phone, reg):
        member = Member.objects.create(name=name, phone=phone, reg_no=reg)
        MemberMembership.objects.create(
            member=member,
            package=self.pkg,
            plan='Monthly',
            membership_type='Gym',
            start_date=self.today - timedelta(days=60),
            end_date=self.today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        return member

    def test_list_matches_hub_count_and_excludes_recent_present(self):
        stale = self._active('Stale Fu', '+919911110001', 'FU001')
        fresh = self._active('Fresh Fu', '+919911110002', 'FU002')
        never = self._active('Never Fu', '+919911110003', 'FU003')
        AttendanceRecord.objects.create(
            member=stale,
            date=self.today - timedelta(days=10),
            status=AttendanceRecord.STATUS_PRESENT,
        )
        AttendanceRecord.objects.create(
            member=fresh,
            date=self.today - timedelta(days=1),
            status=AttendanceRecord.STATUS_PRESENT,
        )

        hub = self.client.get(reverse('members:attendance'))
        self.assertEqual(hub.context['followup_needed_count'], 2)

        page = self.client.get(reverse('members:attendance_followup'))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context['followup_needed_count'], 2)
        self.assertEqual(page.context['sort'], 'inactive')
        self.assertEqual(page.context['streak_days'], 30)
        self.assertEqual(len(page.context['podium']), 2)
        names = [row['member'].name for row in page.context['page_obj'].object_list]
        self.assertIn('Stale Fu', names)
        self.assertIn('Never Fu', names)
        self.assertNotIn('Fresh Fu', names)
        # Never ranks before stale (longest gap)
        self.assertEqual(names[0], 'Never Fu')
        self.assertContains(page, 'Need follow-up')
        self.assertContains(page, 'Nudge')
        self.assertContains(page, reverse('members:member_detail', args=[stale.pk]))
        for row in page.context['page_obj'].object_list:
            self.assertIn('present_in_window', row)
            self.assertIn('streak_pct', row)
            self.assertIn('rank', row)

    def test_search_filters_followup_rows(self):
        self._active('Alpha Quiet', '+919911110011', 'FU011')
        self._active('Beta Quiet', '+919911110012', 'FU012')
        resp = self.client.get(reverse('members:attendance_followup'), {'search': 'Alpha'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['followup_match_count'], 1)
        self.assertEqual(resp.context['followup_needed_count'], 2)
        names = [row['member'].name for row in resp.context['page_obj'].object_list]
        self.assertEqual(names, ['Alpha Quiet'])

    def test_default_page_size_is_forty(self):
        for i in range(41):
            self._active(f'Quiet {i}', f'+91991113{i:04d}', f'FU2{i:03d}')
        resp = self.client.get(reverse('members:attendance_followup'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['followup_needed_count'], 41)
        self.assertEqual(len(resp.context['page_obj'].object_list), 40)
        self.assertTrue(resp.context['page_obj'].has_next())

    def test_sort_least_present(self):
        low = self._active('Low Present', '+919911110031', 'FU031')
        high = self._active('High Present', '+919911110032', 'FU032')
        # Both inactive beyond 7d; high has more days present in 30d window
        AttendanceRecord.objects.create(
            member=low,
            date=self.today - timedelta(days=10),
            status=AttendanceRecord.STATUS_PRESENT,
        )
        for offset in (10, 12, 14, 16, 18):
            AttendanceRecord.objects.create(
                member=high,
                date=self.today - timedelta(days=offset),
                status=AttendanceRecord.STATUS_PRESENT,
            )
        resp = self.client.get(
            reverse('members:attendance_followup'), {'sort': 'present'}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['sort'], 'present')
        names = [row['member'].name for row in resp.context['page_obj'].object_list]
        self.assertLess(names.index('Low Present'), names.index('High Present'))
        low_row = next(
            r for r in resp.context['page_obj'].object_list if r['member'].name == 'Low Present'
        )
        self.assertEqual(low_row['present_in_window'], 1)

    def test_config_days_change_who_appears(self):
        member = self._active('Border Fu', '+919911110021', 'FU021')
        AttendanceRecord.objects.create(
            member=member,
            date=self.today - timedelta(days=5),
            status=AttendanceRecord.STATUS_PRESENT,
        )
        # Default 7 days → present 5 days ago → not needed
        resp = self.client.get(reverse('members:attendance_followup'))
        names = [row['member'].name for row in resp.context['page_obj'].object_list]
        self.assertNotIn('Border Fu', names)

        self.profile.attendance_followup_days = 3
        self.profile.save(update_fields=['attendance_followup_days', 'updated_at'])
        resp = self.client.get(reverse('members:attendance_followup'))
        names = [row['member'].name for row in resp.context['page_obj'].object_list]
        self.assertIn('Border Fu', names)
        self.assertEqual(resp.context['followup_days'], 3)

    def test_nav_nudge_sticker_and_config_copy(self):
        html = self.client.get(reverse('members:attendance')).content.decode()
        self.assertIn(reverse('members:attendance_followup'), html)
        self.assertIn('nav-link--nudge-pulse', html)
        self.assertIn('shg-nav-sticker--nudge', html)
        cfg = self.client.get(reverse('members:gym_configuration_settings')).content.decode()
        self.assertIn('Attendance → Need follow-up', cfg)
