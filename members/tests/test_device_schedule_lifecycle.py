"""End-date changes must move the scheduled door BLOCK."""

from datetime import date, timedelta

from django.test import TestCase, override_settings

from members.membership_addon import apply_addon_days, remove_addon_days
from members.models import (
    GymProfileSettings,
    Member,
    MemberMembership,
    MembershipPackage,
    ScheduledDeviceBlock,
)
from members.utils.scheduled_blocks import _block_time_for


@override_settings(DEVICE_COMMANDS_LIVE=False)
class AddonRescheduleTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_block_on_expiry = True
        gym.save()
        self.member = Member.objects.create(reg_no='AD1', name='Addon Person', phone='+919811100001')
        self.package = MembershipPackage.objects.create(
            name='Monthly Test',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=1000,
            rack_rate=1000,
            is_active=True,
        )
        start = date.today()
        end = start + timedelta(days=30)
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            package=self.package,
            start_date=start,
            end_date=end,
            status=MemberMembership.STATUS_ACTIVE,
        )
        ScheduledDeviceBlock.objects.create(
            member=self.member,
            membership=self.membership,
            scheduled_at=_block_time_for(end),
        )

    def test_apply_addon_days_moves_scheduled_block(self):
        old = ScheduledDeviceBlock.objects.get(member=self.member, status=ScheduledDeviceBlock.STATUS_PENDING)
        apply_addon_days(self.membership, 10, unit='days')
        self.membership.refresh_from_db()
        pending = ScheduledDeviceBlock.objects.filter(
            member=self.member, status=ScheduledDeviceBlock.STATUS_PENDING,
        )
        self.assertEqual(pending.count(), 1)
        self.assertEqual(pending.get().scheduled_at, _block_time_for(self.membership.end_date))
        old.refresh_from_db()
        self.assertEqual(old.status, ScheduledDeviceBlock.STATUS_CANCELLED)

    def test_remove_addon_days_moves_scheduled_block(self):
        apply_addon_days(self.membership, 7, unit='days')
        remove_addon_days(self.membership)
        self.membership.refresh_from_db()
        pending = ScheduledDeviceBlock.objects.get(
            member=self.member, status=ScheduledDeviceBlock.STATUS_PENDING,
        )
        self.assertEqual(pending.scheduled_at, _block_time_for(self.membership.end_date))

    @override_settings(DEVICE_COMMANDS_LIVE=True)
    def test_addon_on_expired_blocked_member_restores_door(self):
        from members.models import Device, DeviceCommandLog, DeviceCommandQueue
        from members.utils.device_access import queue_device_command

        Device.objects.create(serial_number='NCD8250200429', is_active=True)
        Device.objects.create(serial_number='NCD8250200425', is_active=True)
        self.membership.end_date = date.today() - timedelta(days=1)
        self.membership.save(update_fields=['end_date'])
        self.membership.refresh_status(save=True)
        queue_device_command(self.member, action=DeviceCommandLog.ACTION_BLOCK)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_device_blocked)

        apply_addon_days(self.membership, 5, unit='days')
        self.member.refresh_from_db()
        self.membership.refresh_from_db()
        self.assertFalse(self.member.is_device_blocked)
        self.assertEqual(self.membership.status, MemberMembership.STATUS_ACTIVE)
        self.assertTrue(
            DeviceCommandQueue.objects.filter(
                cmd_body__startswith='DATA UPDATE USERINFO PIN=9811100001',
            ).exists()
        )
