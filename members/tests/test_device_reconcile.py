"""Hourly reader reconciliation: blocked-on-reader delete, missing-door restore."""

from datetime import date, timedelta

from django.test import TestCase, override_settings

from members.models import (
    Device,
    DeviceBioTemplate,
    DeviceCommandQueue,
    DevicePinUser,
    GymProfileSettings,
    Member,
    MemberMembership,
)
from members.utils.device_reconcile import reconcile_blocked_on_readers, reconcile_missing_on_readers

PIN = '9811100001'
FACE = (
    f'Pin={PIN}\tNo=0\tIndex=0\tValid=1\tDuress=0\tType=9'
    '\tMajorVer=39\tMinorVer=1\tFormat=0\tTmp=QUJDRA=='
)


@override_settings(DEVICE_COMMANDS_LIVE=True)
class DeviceReconcileTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.save()
        self.primary = Device.objects.create(serial_number='NCD8250200429', name='Main', is_active=True)
        self.secondary = Device.objects.create(serial_number='NCD8250200425', name='Second', is_active=True)

    def test_blocked_on_roster_queues_delete_and_clears_roster(self):
        member = Member.objects.create(
            reg_no='RC1', name='Blocked Guy', phone=f'+91{PIN}', is_device_blocked=True,
        )
        DevicePinUser.objects.create(
            device_sn=self.primary.serial_number, pin=PIN, name='Blocked Guy',
            device=self.primary, matched_member=member,
        )
        DeviceBioTemplate.objects.create(
            device=self.primary, pin=PIN, bio_type=9, bio_no=0, bio_index=0,
            raw_line=FACE, template_hash='a' * 40,
        )
        result = reconcile_blocked_on_readers()
        self.assertEqual(result['queued_members'], 1)
        self.assertEqual(result['queued_commands'], 2)
        self.assertFalse(DevicePinUser.objects.filter(pin=PIN).exists())
        self.assertTrue(DeviceBioTemplate.objects.filter(pin=PIN).exists())
        deletes = list(DeviceCommandQueue.objects.values_list('cmd_body', flat=True))
        self.assertEqual(len(deletes), 2)
        self.assertTrue(all(c == f'DATA DELETE USERINFO PIN={PIN}' for c in deletes))

    def test_missing_on_secondary_queues_userinfo_and_face(self):
        member = Member.objects.create(reg_no='RC2', name='Active Guy', phone=f'+91{PIN}')
        MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=date.today() - timedelta(days=5),
            end_date=date.today() + timedelta(days=25),
            status=MemberMembership.STATUS_ACTIVE,
        )
        DevicePinUser.objects.create(
            device_sn=self.primary.serial_number, pin=PIN, name='Active Guy',
            device=self.primary, matched_member=member,
        )
        DeviceBioTemplate.objects.create(
            device=self.primary, pin=PIN, bio_type=9, bio_no=0, bio_index=0,
            raw_line=FACE, template_hash='b' * 40,
        )
        result = reconcile_missing_on_readers()
        self.assertEqual(result['queued_members'], 1)
        bodies = list(
            DeviceCommandQueue.objects.filter(device=self.secondary)
            .order_by('cmd_id')
            .values_list('cmd_body', flat=True)
        )
        self.assertTrue(bodies[0].startswith(f'DATA UPDATE USERINFO PIN={PIN}'))
        self.assertTrue(any(c.startswith('DATA UPDATE BIODATA') for c in bodies))
        self.assertFalse(DeviceCommandQueue.objects.filter(device=self.primary).exists())
