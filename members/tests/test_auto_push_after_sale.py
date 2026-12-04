"""Auto push to readers after new-member / renewal sale (no wait for manual push)."""
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase

from members.models import (
    DeviceCommandLog,
    GymProfileSettings,
    Member,
    MemberMembership,
    PaymentHistory,
)
from members.utils.device_access import sync_member_reader_after_sale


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
