"""Registration number reissue (series → next allocate only)."""

from datetime import date, timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.test import TestCase, override_settings
from django.urls import reverse

from members.models import (
    Member,
    MemberMembership,
    MemberRegNoChangeLog,
    MembershipPackage,
    PaymentHistory,
    RegNoSeries,
    Role,
    UserRole,
)
from members.utils.reg_no_reassign import reissue_member_reg_no
from members.utils.reg_no_series import allocate_reg_no


@override_settings(DEVICE_COMMANDS_LIVE=False)
class RegNoReissueServiceTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_superuser('reg_owner', 'o@example.com', 'pass')
        RegNoSeries.objects.get_or_create(key='B', defaults={'next_number': 1})
        self.member = Member.objects.create(
            reg_no='A99',
            name='Reissue Test',
            phone='+919811100001',
            client_id='9811100001',
        )

    def test_reissue_updates_reg_and_logs(self):
        before_payments = PaymentHistory.objects.filter(member=self.member).count()
        new_reg = reissue_member_reg_no(
            self.member,
            target_series='B',
            actor=self.owner,
            source=MemberRegNoChangeLog.SOURCE_PROFILE,
        )
        self.member.refresh_from_db()
        self.assertTrue(new_reg.upper().startswith('B'))
        self.assertEqual(self.member.reg_no, new_reg)
        self.assertEqual(self.member.client_id, '9811100001')
        log = MemberRegNoChangeLog.objects.get(member=self.member)
        self.assertEqual(log.old_reg_no, 'A99')
        self.assertEqual(log.new_reg_no, new_reg)
        self.assertEqual(log.target_series, 'B')
        self.assertEqual(
            PaymentHistory.objects.filter(member=self.member).count(),
            before_payments,
        )

    def test_staff_without_verb_denied(self):
        staff = User.objects.create_user('reg_staff', password='pass', is_staff=True)
        with self.assertRaises(PermissionDenied):
            reissue_member_reg_no(
                self.member,
                target_series='B',
                actor=staff,
                source=MemberRegNoChangeLog.SOURCE_PROFILE,
            )


@override_settings(DEVICE_COMMANDS_LIVE=False)
class RenewRegNoReissueTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser('renew_reg', 'r@example.com', 'pass')
        self.client.force_login(self.admin)
        RegNoSeries.objects.get_or_create(key='B', defaults={'next_number': 10})
        self.member = Member.objects.create(
            reg_no='RNREG1',
            name='Renew Reg',
            phone='+919811100002',
        )
        self.package = MembershipPackage.objects.create(
            name='Monthly Reissue',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=1000,
            rack_rate=1000,
            is_active=True,
        )
        self.url = reverse('members:renew_member', args=[self.member.pk])

    def _post(self, extra=None):
        today = date.today()
        payload = {
            'program_selection': 'GP',
            'package': self.package.pk,
            'renewal_start_date': today.isoformat(),
            'add_on_days': 0,
            'amount': '1000',
            'rem_amount': '0',
            'payment_method': 'CASH',
            'phone': '9811100002',
        }
        if extra:
            payload.update(extra)
        return self.client.post(self.url, payload)

    def test_renew_without_checkbox_keeps_reg_no(self):
        resp = self._post()
        self.assertEqual(resp.status_code, 302, getattr(resp, 'url', ''))
        self.member.refresh_from_db()
        self.assertEqual(self.member.reg_no, 'RNREG1')
        self.assertFalse(MemberRegNoChangeLog.objects.filter(member=self.member).exists())

    def test_renew_with_checkbox_reissues_and_links_payment(self):
        resp = self._post({
            'reissue_reg_no': 'on',
            'reg_no_series': 'B',
            'reissue_reg_reason': 'Series move on renew',
        })
        self.assertEqual(resp.status_code, 302, getattr(resp, 'url', ''))
        self.member.refresh_from_db()
        self.assertNotEqual(self.member.reg_no, 'RNREG1')
        log = MemberRegNoChangeLog.objects.get(member=self.member)
        self.assertEqual(log.source, MemberRegNoChangeLog.SOURCE_RENEW)
        self.assertIsNotNone(log.payment_id)
        self.assertEqual(
            PaymentHistory.objects.filter(member_id=self.member.pk).count(),
            1,
        )


class ProfileReissueViewTests(TestCase):
    def setUp(self):
        gym_owner = Role.objects.get(name='Gym Owner')
        self.owner = User.objects.create_user('prof_owner', 'p@example.com', 'pass')
        UserRole.objects.create(user=self.owner, role=gym_owner, is_active=True)
        self.staff = User.objects.create_user('prof_staff', password='pass', is_staff=True)
        RegNoSeries.objects.get_or_create(key='A', defaults={'next_number': 50})
        self.member = Member.objects.create(
            reg_no='PROF1',
            name='Profile Reissue',
            phone='+919811100003',
        )
        self.url = reverse('members:member_reissue_reg_no', args=[self.member.pk])

    def test_staff_gets_403_on_post(self):
        self.client.force_login(self.staff)
        resp = self.client.post(self.url, {'reg_no_series': 'A', 'reason': 'nope'})
        self.assertEqual(resp.status_code, 403)

    def test_owner_can_reissue_from_profile(self):
        self.client.force_login(self.owner)
        resp = self.client.post(self.url, {'reg_no_series': 'A', 'reason': 'test'})
        self.assertEqual(resp.status_code, 302)
        self.member.refresh_from_db()
        self.assertNotEqual(self.member.reg_no, 'PROF1')
        self.assertTrue(
            MemberRegNoChangeLog.objects.filter(
                member=self.member,
                source=MemberRegNoChangeLog.SOURCE_PROFILE,
            ).exists()
        )


class AllocatorMonotonicTests(TestCase):
    def test_allocate_unique_in_series(self):
        RegNoSeries.objects.update_or_create(key='D', defaults={'next_number': 1})
        a = allocate_reg_no('D')
        b = allocate_reg_no('D')
        self.assertNotEqual(a, b)