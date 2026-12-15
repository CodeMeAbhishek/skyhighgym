"""Auto push to readers after new-member / renewal sale (no wait for manual push)."""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings

from members.models import (
    Device,
    DeviceCommandLog,
    GymProfileSettings,
    Member,
    MemberMembership,
    PaymentHistory,
    PendingSaleDeviceSync,
)
from members.utils.device_access import (
    process_pending_sale_device_sync,
    process_pending_sale_device_syncs,
    queue_device_command,
    schedule_reader_sync_after_sale,
    sync_member_reader_after_sale,
)
from members.utils.device_reconcile import reconcile_missing_on_readers


class SyncMemberReaderAfterSaleTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_enroll_new_members = True
        gym.auto_enroll_on_renewal = True
        gym.auto_block_on_expiry = True
        gym.save()
        self.member = Member.objects.create(
            reg_no='PUSH1',
            name='Push Case',
            phone='+919876543210',
            first_name='Push',
            last_name='Case',
            client_id='9876543210',
        )
        today = date.today()
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=today,
            end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=today,
            amount=Decimal('3000'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
        )

    @patch('members.utils.device_access.queue_device_command')
    def test_active_sale_enrolls_when_not_blocked(self, queue_cmd):
        with patch('members.utils.scheduled_blocks.schedule_block_for_membership') as sched, \
             patch('members.utils.scheduled_blocks.sync_payment_due_device_access') as sync_due, \
             patch('members.utils.scheduled_blocks.member_has_overdue_payment_due', return_value=False):
            sync_member_reader_after_sale(
                self.member,
                membership=self.membership,
                payment=self.payment,
                enroll_mode='new',
                detail='test new',
            )
            sched.assert_called_once()
            sync_due.assert_called_once()
        queue_cmd.assert_called_once()
        self.assertEqual(
            queue_cmd.call_args.kwargs['action'],
            DeviceCommandLog.ACTION_ENROLL,
        )

    @patch('members.utils.device_access.queue_device_command')
    def test_blocked_member_gets_unblock_on_renewal(self, queue_cmd):
        self.member.is_device_blocked = True
        self.member.save(update_fields=['is_device_blocked'])
        with patch('members.utils.scheduled_blocks.schedule_block_for_membership'), \
             patch('members.utils.scheduled_blocks.sync_payment_due_device_access'), \
             patch('members.utils.scheduled_blocks.member_has_overdue_payment_due', return_value=False):
            sync_member_reader_after_sale(
                self.member,
                membership=self.membership,
                payment=self.payment,
                enroll_mode='renewal',
            )
        self.assertEqual(
            queue_cmd.call_args.kwargs['action'],
            DeviceCommandLog.ACTION_UNBLOCK,
        )

    @patch('members.utils.device_access.queue_device_command')
    def test_overdue_rem_skips_push(self, queue_cmd):
        with patch('members.utils.scheduled_blocks.schedule_block_for_membership'), \
             patch('members.utils.scheduled_blocks.sync_payment_due_device_access'), \
             patch('members.utils.scheduled_blocks.member_has_overdue_payment_due', return_value=True):
            result = sync_member_reader_after_sale(
                self.member,
                membership=self.membership,
                payment=self.payment,
                enroll_mode='renewal',
            )
        self.assertIsNone(result)
        queue_cmd.assert_not_called()

    @patch('members.utils.device_access.queue_device_command')
    def test_frozen_membership_skips_push(self, queue_cmd):
        self.membership.is_suspended = True
        self.membership.status = MemberMembership.STATUS_FROZEN
        self.membership.save(update_fields=['is_suspended', 'status'])
        with patch('members.utils.scheduled_blocks.schedule_block_for_membership'), \
             patch('members.utils.scheduled_blocks.sync_payment_due_device_access'), \
             patch('members.utils.scheduled_blocks.member_has_overdue_payment_due', return_value=False):
            result = sync_member_reader_after_sale(
                self.member,
                membership=self.membership,
                payment=self.payment,
                enroll_mode='renewal',
            )
        self.assertIsNone(result)
        queue_cmd.assert_not_called()

    @patch('members.utils.device_access.queue_device_command')
    def test_auto_enroll_flag_off_skips_push_but_schedules(self, queue_cmd):
        gym = GymProfileSettings.load()
        gym.auto_enroll_new_members = False
        gym.save(update_fields=['auto_enroll_new_members'])
        with patch('members.utils.scheduled_blocks.schedule_block_for_membership') as sched, \
             patch('members.utils.scheduled_blocks.sync_payment_due_device_access'):
            result = sync_member_reader_after_sale(
                self.member,
                membership=self.membership,
                payment=self.payment,
                enroll_mode='new',
            )
        sched.assert_called_once()
        self.assertIsNone(result)
        queue_cmd.assert_not_called()


@override_settings(DEVICE_COMMANDS_LIVE=False)
class ScheduleReaderSyncAfterSaleTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_enroll_new_members = True
        gym.auto_enroll_on_renewal = True
        gym.save()
        self.member = Member.objects.create(
            reg_no='PUSH2',
            name='Outbox Case',
            phone='+919811122233',
            first_name='Outbox',
            last_name='Case',
            client_id='9811122233',
        )
        today = date.today()
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=today,
            end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.payment = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=today,
            amount=Decimal('3000'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
        )

    def test_schedule_creates_pending_and_enrolls_without_userpic(self):
        with patch('members.utils.scheduled_blocks.schedule_block_for_membership') as sched, \
             patch('members.utils.scheduled_blocks.sync_payment_due_device_access'), \
             patch('members.utils.scheduled_blocks.member_has_overdue_payment_due', return_value=False), \
             patch('members.utils.device_access.push_member_userpic') as userpic, \
             patch('members.utils.device_access.queue_device_command') as queue_cmd:
            queue_cmd.return_value = DeviceCommandLog(
                member=self.member,
                action=DeviceCommandLog.ACTION_ENROLL,
                status=DeviceCommandLog.STATUS_DRY_RUN,
            )
            pending = schedule_reader_sync_after_sale(
                self.member,
                membership=self.membership,
                payment=self.payment,
                enroll_mode='new',
                detail='test outbox',
            )
            sched.assert_called_once()
            queue_cmd.assert_called_once()
            self.assertFalse(queue_cmd.call_args.kwargs.get('include_userpic', True))
            userpic.assert_not_called()
            pending.refresh_from_db()
            self.assertEqual(pending.status, PendingSaleDeviceSync.STATUS_DONE)
            self.assertEqual(PendingSaleDeviceSync.objects.filter(member=self.member).count(), 1)

    def test_crash_before_process_then_cron_enqueues(self):
        pending = PendingSaleDeviceSync.objects.create(
            member=self.member,
            membership_id=self.membership.pk,
            payment_id=self.payment.pk,
            enroll_mode='renewal',
            status=PendingSaleDeviceSync.STATUS_PENDING,
        )
        with patch('members.utils.scheduled_blocks.member_has_overdue_payment_due', return_value=False), \
             patch('members.utils.device_access.queue_device_command') as queue_cmd:
            queue_cmd.return_value = DeviceCommandLog(
                member=self.member,
                action=DeviceCommandLog.ACTION_ENROLL,
                status=DeviceCommandLog.STATUS_DRY_RUN,
            )
            out = process_pending_sale_device_syncs(limit=10)
            self.assertEqual(out['done'], 1)
            queue_cmd.assert_called_once()
            self.assertFalse(queue_cmd.call_args.kwargs.get('include_userpic', True))
            pending.refresh_from_db()
            self.assertEqual(pending.status, PendingSaleDeviceSync.STATUS_DONE)

    def test_process_pending_skips_when_flag_off(self):
        gym = GymProfileSettings.load()
        gym.auto_enroll_on_renewal = False
        gym.save(update_fields=['auto_enroll_on_renewal'])
        pending = PendingSaleDeviceSync.objects.create(
            member=self.member,
            membership_id=self.membership.pk,
            payment_id=self.payment.pk,
            enroll_mode='renewal',
            status=PendingSaleDeviceSync.STATUS_PENDING,
        )
        with patch('members.utils.device_access.queue_device_command') as queue_cmd:
            status = process_pending_sale_device_sync(pending.pk)
            self.assertEqual(status, PendingSaleDeviceSync.STATUS_SKIPPED)
            queue_cmd.assert_not_called()
            pending.refresh_from_db()
            self.assertEqual(pending.status, PendingSaleDeviceSync.STATUS_SKIPPED)


@override_settings(DEVICE_COMMANDS_LIVE=True)
class ReconcileZeroReaderSaleSyncTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.save(update_fields=['allow_push_fingerprint'])
        self.member = Member.objects.create(
            reg_no='PUSH3',
            name='Zero Reader',
            phone='+919900011122',
            first_name='Zero',
            last_name='Reader',
            client_id='9900011122',
        )
        today = date.today()
        MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=today,
            end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.d1 = Device.objects.create(
            name='Primary',
            serial_number='TESTSN0001',
            is_active=True,
        )
        self.d2 = Device.objects.create(
            name='Secondary',
            serial_number='TESTSN0002',
            is_active=True,
        )

    def test_zero_reader_with_sale_sync_enrolls_all_doors(self):
        PendingSaleDeviceSync.objects.create(
            member=self.member,
            enroll_mode='new',
            status=PendingSaleDeviceSync.STATUS_DONE,
        )
        with patch('members.utils.device_access.push_member_access', return_value=2) as push:
            out = reconcile_missing_on_readers(dry_run=False, limit=10)
            self.assertEqual(out['queued_members'], 1)
            push.assert_called_once()
            devices_arg = push.call_args.kwargs.get('devices') or push.call_args[0][3:]
            # devices= keyword
            called_devices = push.call_args.kwargs['devices']
            self.assertEqual(len(called_devices), 2)

    def test_zero_reader_without_sale_sync_skipped(self):
        with patch('members.utils.device_access.push_member_access') as push:
            out = reconcile_missing_on_readers(dry_run=False, limit=10)
            self.assertEqual(out['queued_members'], 0)
            push.assert_not_called()


@override_settings(DEVICE_COMMANDS_LIVE=True)
class QueueDeviceCommandUserpicFlagTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            reg_no='PUSH4',
            name='Userpic Flag',
            phone='+919933344455',
            first_name='Userpic',
            last_name='Flag',
            client_id='9933344455',
        )

    def test_include_userpic_false_skips_cloudinary(self):
        from members.models import DeviceUserMapping

        mapping = DeviceUserMapping.objects.create(
            member=self.member,
            device_user_id='9933344455',
            is_active=True,
            mapping_source=DeviceUserMapping.SOURCE_MANUAL_LINK,
        )
        with patch('members.utils.device_access.push_member_access', return_value=0) as push, \
             patch('members.utils.device_access.push_member_userpic') as userpic, \
             patch('members.utils.device_mapping.ensure_member_device_mapping', return_value=mapping):
            queue_device_command(
                self.member,
                action=DeviceCommandLog.ACTION_ENROLL,
                include_userpic=False,
            )
            push.assert_called_once()
            userpic.assert_not_called()
