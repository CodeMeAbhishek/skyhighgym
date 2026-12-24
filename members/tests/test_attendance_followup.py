"""Attendance Need follow-up board — Config days SSOT + Leaders-style irregular UI."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.enhanced_permissions import (
    assign_role_to_user,
    create_default_roles,
    ensure_attendance_followup_sms_permissions,
    ensure_permission_matrices,
    get_user_permissions,
    has_data_permission,
    has_field_permission,
    has_model_permission,
    seed_job_role_roles,
)
from members.models import (
    AttendanceRecord,
    GymProfileSettings,
    Member,
    MemberMembership,
    MemberNotifyLog,
    MemberSmsLog,
    MembershipPackage,
    Role,
)
from members.utils.attendance_followup_sms import run_followup_sms
from members.utils.member_sms import KIND_FOLLOWUP, render_member_sms
from members.utils.textbee import TextBeeResult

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


@override_settings(
    SECURE_SSL_REDIRECT=False,
    TEXTBEE_API_KEY='test-key',
    TEXTBEE_DEVICE_ID='dev-1',
    SMS_LIVE=True,
    SMS_TEST_PHONES='',
)
class AttendanceFollowupSmsTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        ensure_attendance_followup_sms_permissions()
        self.owner = User.objects.create_superuser(
            'fu_sms_owner', 'fu_sms_owner@example.com', 'pass'
        )
        self.client = Client()
        self.client.force_login(self.owner)
        self.today = timezone.localdate()
        self.profile = GymProfileSettings.load()
        self.profile.attendance_followup_days = 7
        self.profile.allow_sms = True
        self.profile.save(update_fields=['attendance_followup_days', 'allow_sms', 'updated_at'])
        self.pkg = MembershipPackage.objects.create(
            name='FU SMS Pkg',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            is_active=True,
        )
        self.member = self._active('Quiet Member', '+919900001111', 'FUS01')
        gateway = patch('members.utils.member_sms.send_sms')
        self.send_sms = gateway.start()
        self.send_sms.return_value = TextBeeResult(ok=True, batch_id='fu-guard', message='ok')
        self.addCleanup(gateway.stop)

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

    def _staff_client(self, role_name, username):
        user = User.objects.create_user(username, f'{username}@example.com', 'pass', is_staff=True)
        assign_role_to_user(user, role_name)
        client = Client()
        client.force_login(user)
        return client

    def test_followup_templates_are_personalised(self):
        never = render_member_sms(KIND_FOLLOWUP, {'NAME': 'Quiet Member', 'NEVER': True})
        inactive = render_member_sms(
            KIND_FOLLOWUP, {'NAME': 'Quiet Member', 'NEVER': False, 'DAYS': '12'}
        )
        self.assertIn('Quiet Member', never)
        self.assertIn('have not seen you yet', never)
        self.assertIn('12 days', inactive)

    def test_owner_sees_sms_button(self):
        page = self.client.get(reverse('members:attendance_followup'))
        self.assertContains(page, 'followup-sms-btn')
        self.assertContains(page, 'Send reminder SMS to Quiet Member')

    def test_receptionist_sees_sms_button(self):
        client = self._staff_client('Receptionist', 'fu_recep')
        page = client.get(reverse('members:attendance_followup'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'followup-sms-btn')

    def test_trainer_without_tick_cannot_see_or_send(self):
        client = self._staff_client('Personal Trainer', 'fu_trainer')
        page = client.get(reverse('members:attendance_followup'))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'followup-sms-btn')
        resp = client.post(
            reverse('members:attendance_followup_sms', args=[self.member.pk]),
            {'confirm': '1'},
        )
        self.assertEqual(resp.status_code, 403)

    def test_missing_send_sms_does_not_inherit_attendance_change(self):
        role = Role.objects.create(
            name='FU Change Only',
            permissions={
                'AttendanceRecord': {
                    'view': True, 'add': False, 'change': True, 'delete': False,
                }
            },
        )
        user = User.objects.create_user('fu_change', 'fu_change@example.com', 'pass', is_staff=True)
        assign_role_to_user(user, role.name)
        client = Client()
        client.force_login(user)
        page = client.get(reverse('members:attendance_followup'))
        self.assertNotContains(page, 'followup-sms-btn')
        resp = client.post(reverse('members:attendance_followup_sms', args=[self.member.pk]))
        self.assertEqual(resp.status_code, 403)

    @patch('members.utils.member_sms.send_sms')
    def test_automatic_sends_once_per_absence_episode(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b1', message='ok')
        first = run_followup_sms()
        second = run_followup_sms()
        self.assertEqual(first['sent'], 1)
        self.assertEqual(second['sent'], 0)
        self.assertEqual(mock_send.call_count, 1)
        self.assertEqual(
            MemberSmsLog.objects.filter(member=self.member, kind=KIND_FOLLOWUP).count(),
            1,
        )
        body = mock_send.call_args[0][1]
        self.assertIn('Quiet Member', body)

        AttendanceRecord.objects.create(
            member=self.member,
            date=self.today,
            status=AttendanceRecord.STATUS_PRESENT,
        )
        AttendanceRecord.objects.filter(member=self.member, date=self.today).update(
            date=self.today - timedelta(days=10)
        )
        third = run_followup_sms()
        self.assertEqual(third['sent'], 1)
        self.assertEqual(mock_send.call_count, 2)

    @patch('members.utils.member_sms.send_sms')
    def test_manual_click_shows_prior_automatic_send_then_resends(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='b1', message='ok')
        run_followup_sms()
        preview = self.client.post(
            reverse('members:attendance_followup_sms', args=[self.member.pk])
        )
        self.assertEqual(preview.status_code, 200)
        data = preview.json()
        self.assertTrue(data['already_sent'])
        self.assertEqual(data['source'], 'automatic')
        self.assertIn('Quiet Member', data['member_name'])
        self.assertEqual(mock_send.call_count, 1)

        resent = self.client.post(
            reverse('members:attendance_followup_sms', args=[self.member.pk]),
            {'confirm': '1'},
        )
        self.assertEqual(resent.status_code, 200)
        self.assertTrue(resent.json()['sent'])
        self.assertEqual(mock_send.call_count, 2)
        self.assertEqual(
            MemberSmsLog.objects.filter(member=self.member, kind=KIND_FOLLOWUP).count(),
            2,
        )

    @patch('members.utils.member_sms.send_sms')
    def test_automatic_sends_when_allow_sms_off(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='fu-off', message='ok')
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        first = run_followup_sms()
        second = run_followup_sms()
        self.assertEqual(first['sent'], 1)
        self.assertEqual(second['sent'], 0)
        self.assertEqual(mock_send.call_count, 1)
        self.assertEqual(
            MemberSmsLog.objects.filter(member=self.member, kind=KIND_FOLLOWUP).count(),
            1,
        )

    @patch('members.utils.member_sms.send_sms')
    def test_prior_allow_sms_skip_is_retried_once(self, mock_send):
        mock_send.return_value = TextBeeResult(ok=True, batch_id='fu-retry', message='ok')
        MemberNotifyLog.objects.create(
            member=self.member,
            channel=MemberNotifyLog.CHANNEL_SMS,
            kind=KIND_FOLLOWUP,
            ref_key='fu:a:never',
            status=MemberNotifyLog.STATUS_SKIPPED,
            recipient=self.member.phone,
            detail='sms_gate_off',
        )
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        first = run_followup_sms()
        second = run_followup_sms()
        self.assertEqual(first['sent'], 1)
        self.assertEqual(second['sent'], 0)
        self.assertEqual(mock_send.call_count, 1)

    @patch('members.utils.member_sms.send_sms')
    def test_manual_send_still_needs_allow_sms(self, mock_send):
        self.profile.allow_sms = False
        self.profile.save(update_fields=['allow_sms'])
        resp = self.client.post(
            reverse('members:attendance_followup_sms', args=[self.member.pk]),
            {'confirm': '1'},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()['sent'])
        self.assertIn('turned off', resp.json()['message'])
        mock_send.assert_not_called()
        self.assertFalse(
            MemberSmsLog.objects.filter(member=self.member, kind=KIND_FOLLOWUP).exists()
        )


@override_settings(SECURE_SSL_REDIRECT=False)
class DeveloperOwnerAccessTests(TestCase):
    """Developer superuser matches gym-owner access; staff developer stays Staff."""

    def setUp(self):
        create_default_roles()
        ensure_permission_matrices()
        seed_job_role_roles()
        ensure_attendance_followup_sms_permissions()
        self.today = timezone.localdate()
        self.profile = GymProfileSettings.load()
        self.profile.attendance_followup_days = 7
        self.profile.save(update_fields=['attendance_followup_days', 'updated_at'])
        self.pkg = MembershipPackage.objects.create(
            name='Dev FU Pkg',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            is_active=True,
        )
        self.member = Member.objects.create(
            name='Quiet Member', phone='+919900001111', reg_no='DEVFU1',
        )
        MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            plan='Monthly',
            membership_type='Gym',
            start_date=self.today - timedelta(days=60),
            end_date=self.today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self._deny_admin_followup_sms()
        self._deny_staff_followup_sms()

    def _deny_admin_followup_sms(self):
        role = Role.objects.get(name='Admin')
        perms = dict(role.permissions or {})
        perms.pop('AttendanceRecord', None)
        role.permissions = perms
        role.save(update_fields=['permissions'])

    def _deny_staff_followup_sms(self):
        role = Role.objects.get(name='Staff')
        perms = dict(role.permissions or {})
        att = dict(perms.get('AttendanceRecord') or {})
        att.update({
            'view': True, 'add': True, 'change': True, 'delete': False, 'send_sms': False,
        })
        perms['AttendanceRecord'] = att
        role.permissions = perms
        role.save(update_fields=['permissions'])

    def _login(self, user):
        client = Client()
        client.force_login(user)
        return client

    def test_developer_superuser_matches_owner_permissions(self):
        developer = User.objects.create_superuser(
            'macwinadmin', 'macwinproductions@gmail.com', 'pass'
        )
        assign_role_to_user(developer, 'Admin')
        self.assertTrue(has_model_permission(developer, 'AttendanceRecord', 'send_sms'))
        self.assertTrue(has_model_permission(developer, 'Employee', 'delete'))
        self.assertTrue(has_field_permission(developer, 'Member', 'phone', 'edit'))
        self.assertTrue(has_data_permission(developer, self.member, 'change'))
        packed = get_user_permissions(developer)
        self.assertTrue(packed['is_superuser'])

        owner = User.objects.create_superuser(
            'fu_owner_bypass', 'fu_owner_bypass@example.com', 'pass'
        )
        self.assertTrue(has_model_permission(owner, 'AttendanceRecord', 'send_sms'))
        self.assertTrue(get_user_permissions(owner)['is_superuser'])

        page = self._login(developer).get(reverse('members:attendance_followup'))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'followup-sms-btn')

    def test_developer_staff_follows_staff_send_sms_tick(self):
        developer_staff = User.objects.create_user(
            'macwinstaff', 'alphapeakmode@gmail.com', 'pass', is_staff=True
        )
        assign_role_to_user(developer_staff, 'Staff')
        self.assertFalse(has_model_permission(developer_staff, 'AttendanceRecord', 'send_sms'))
        self.assertFalse(get_user_permissions(developer_staff)['is_superuser'])

        client = self._login(developer_staff)
        page = client.get(reverse('members:attendance_followup'))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, 'followup-sms-btn')
        resp = client.post(
            reverse('members:attendance_followup_sms', args=[self.member.pk]),
            {'confirm': '1'},
        )
        self.assertEqual(resp.status_code, 403)
