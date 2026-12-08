"""Configuration flags gate desk staff; owners keep full ops access."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.enhanced_permissions import (
    _JOB_ROLE_PERMISSIONS,
    assign_role_for_employee,
    force_sync_job_role_permissions,
    seed_job_role_roles,
)
from members.forms import PaymentHistoryForm, RenewalForm
from members.models import (
    Employee,
    GymProfileSettings,
    Member,
    MemberMembership,
    MembershipPackage,
    MembershipSettings,
    PunchLog,
    Role,
    UserRole,
)
from members.utils.gym_config import STAFF_GATED_FLAGS, gym_config_allows

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class GymConfigOwnerBypassTests(TestCase):
    def setUp(self):
        seed_job_role_roles()
        force_sync_job_role_permissions(tuple(_JOB_ROLE_PERMISSIONS.keys()))

        self.owner = User.objects.create_superuser(
            'cfg_owner', 'cfg_owner@skyhigh.test', 'pass'
        )
        gym_owner = Role.objects.get(name='Gym Owner')
        UserRole.objects.get_or_create(
            user=self.owner, role=gym_owner, defaults={'is_active': True}
        )

        # Front Desk has transfer/freeze RBAC so Config gates are what block them.
        self.staff = User.objects.create_user(
            username='cfg_staff',
            email='cfg_staff@skyhigh.test',
            password='pass',
            is_staff=True,
        )
        self.emp = Employee.objects.create(
            name='Cfg Staff',
            phone='+919911000001',
            email='cfg_staff@skyhigh.test',
            job_roles=[Employee.JOB_FRONT_DESK],
            user=self.staff,
        )
        assign_role_for_employee(self.emp)
        if hasattr(self.staff, '_vfg_perm_cache'):
            del self.staff._vfg_perm_cache

        self.profile = GymProfileSettings.load()
        self.today = timezone.localdate()
        self.pkg = MembershipPackage.objects.create(
            name='Cfg GT',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            is_active=True,
        )
        self.member = Member.objects.create(
            name='Cfg Mem', phone='9111222333', reg_no='CFG001'
        )
        self.membership = MemberMembership.objects.create(
            member=self.member,
            package=self.pkg,
            plan='Monthly',
            start_date=self.today - timedelta(days=10),
            end_date=self.today + timedelta(days=20),
            status=MemberMembership.STATUS_ACTIVE,
        )

        self.owner_client = Client()
        self.owner_client.force_login(self.owner)
        self.staff_client = Client()
        self.staff_client.force_login(self.staff)

    def _turn_off_staff_gates(self):
        for flag in STAFF_GATED_FLAGS:
            if flag == 'allow_freeze_membership':
                continue
            setattr(self.profile, flag, False)
        self.profile.save()
        ms = MembershipSettings.load()
        ms.allow_freeze_membership = False
        ms.save(update_fields=['allow_freeze_membership', 'updated_at'])

    def test_helper_owner_true_staff_follows_flag(self):
        self._turn_off_staff_gates()
        for flag in STAFF_GATED_FLAGS:
            with self.subTest(flag=flag):
                self.assertTrue(gym_config_allows(self.owner, flag))
                self.assertFalse(gym_config_allows(self.staff, flag))

        self.profile.allow_transfer_membership = True
        self.profile.save(update_fields=['allow_transfer_membership', 'updated_at'])
        self.assertTrue(gym_config_allows(self.staff, 'allow_transfer_membership'))

    def test_staff_blocked_owner_allowed_when_transfer_off(self):
        self.profile.allow_transfer_membership = False
        self.profile.save(update_fields=['allow_transfer_membership', 'updated_at'])
        url = reverse(
            'members:transfer_membership',
            kwargs={'pk': self.member.pk, 'membership_pk': self.membership.pk},
        )
        self.assertEqual(self.staff_client.get(url).status_code, 403)
        self.assertEqual(self.owner_client.get(url).status_code, 200)

    def test_staff_blocked_owner_allowed_when_freeze_off(self):
        ms = MembershipSettings.load()
        ms.allow_freeze_membership = False
        ms.minimum_freeze_days = 1
        ms.maximum_freeze_days = 30
        ms.require_freeze_fee = False
        ms.save()
        url = reverse(
            'members:freeze_membership',
            kwargs={'pk': self.member.pk, 'membership_pk': self.membership.pk},
        )
        staff_resp = self.staff_client.get(url)
        self.assertEqual(staff_resp.status_code, 302)
        self.assertIn(
            reverse('members:member_detail', kwargs={'pk': self.member.pk}),
            staff_resp.url,
        )
        self.assertEqual(self.owner_client.get(url).status_code, 200)

    def test_attendance_search_staff_ignored_owner_enforced(self):
        self.profile.allow_member_search_in_attendance = False
        self.profile.save(update_fields=['allow_member_search_in_attendance', 'updated_at'])
        PunchLog.objects.create(
            member=self.member,
            pin='1',
            punched_at=timezone.now(),
            device_sn='TESTSN',
        )
        url = reverse('members:attendance_live')
        staff_resp = self.staff_client.get(url, {'search': 'NOMATCHXYZ'})
        self.assertEqual(staff_resp.status_code, 200)
        self.assertContains(staff_resp, self.member.name)
        self.assertNotContains(staff_resp, 'att_member_search')

        owner_resp = self.owner_client.get(url, {'search': 'NOMATCHXYZ'})
        self.assertEqual(owner_resp.status_code, 200)
        self.assertNotContains(owner_resp, self.member.name)
        self.assertContains(owner_resp, 'att_member_search')

    def test_forms_owner_skips_min_today_when_flags_off(self):
        self.profile.allow_back_date_invoice = False
        self.profile.allow_change_package_start_date = False
        self.profile.save(
            update_fields=[
                'allow_back_date_invoice',
                'allow_change_package_start_date',
                'updated_at',
            ]
        )
        staff_pay = PaymentHistoryForm(member=self.member, is_adding=True, user=self.staff)
        owner_pay = PaymentHistoryForm(member=self.member, is_adding=True, user=self.owner)
        self.assertEqual(
            staff_pay.fields['payment_date'].widget.attrs.get('min'),
            str(self.today),
        )
        self.assertNotIn('min', owner_pay.fields['payment_date'].widget.attrs)

        staff_renew = RenewalForm(member=self.member, user=self.staff)
        owner_renew = RenewalForm(member=self.member, user=self.owner)
        self.assertEqual(
            staff_renew.fields['renewal_start_date'].widget.attrs.get('min'),
            str(self.today),
        )
        self.assertNotIn('min', owner_renew.fields['renewal_start_date'].widget.attrs)
