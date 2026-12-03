"""Remaining-amount due date → biometric block; clearing dues → unblock."""

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from members.models import (
    DeviceCommandLog,
    GymProfileSettings,
    Member,
    MemberMembership,
    PaymentHistory,
    ScheduledDeviceBlock,
)
from members.utils.scheduled_blocks import (
    execute_pending_scheduled_blocks,
    schedule_block_for_membership,
    schedule_block_for_payment_due,
    sync_payment_due_device_access,
)


class PaymentDueDeviceBlockTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_block_on_expiry = True
        gym.device_block_grace_days = 0
        gym.save()
        self.today = timezone.localdate()
        self.member = Member.objects.create(
            reg_no='PDUE1',
            name='Due Block Member',
            phone='+919800001111',
            first_name='Due',
            last_name='Block',
        )
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Monthly',
            start_date=self.today,
            end_date=self.today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )

    def _payment(self, *, rem, due):
        return PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=self.today,
            amount=Decimal('300.00'),
            rem_amount=Decimal(str(rem)),
            rem_amount_due_date=due,
            payment_type='GYM',
            payment_method='OTHER',
        )

    def test_schedule_payment_due_block_on_due_date_morning(self):
        payment = self._payment(rem='2700.00', due=self.today + timedelta(days=6))
        row = schedule_block_for_payment_due(payment)
        self.assertIsNotNone(row)
        self.assertEqual(row.kind, ScheduledDeviceBlock.KIND_PAYMENT_DUE)
        self.assertEqual(row.payment_id, payment.pk)
        self.assertEqual(row.status, ScheduledDeviceBlock.STATUS_PENDING)
        self.assertEqual(timezone.localtime(row.scheduled_at).date(), payment.rem_amount_due_date)

    def test_membership_renewal_does_not_cancel_payment_due_block(self):
        payment = self._payment(rem='2700.00', due=self.today + timedelta(days=6))
        schedule_block_for_payment_due(payment)
        schedule_block_for_membership(self.membership)
        self.assertTrue(
            ScheduledDeviceBlock.objects.filter(
                payment=payment,
                kind=ScheduledDeviceBlock.KIND_PAYMENT_DUE,
                status=ScheduledDeviceBlock.STATUS_PENDING,
            ).exists()
        )

    @patch('members.utils.device_access.queue_device_command')
    def test_execute_blocks_even_when_membership_still_active(self, mock_queue):
        mock_queue.return_value = DeviceCommandLog.objects.create(
            member=self.member,
            action=DeviceCommandLog.ACTION_BLOCK,
            status=DeviceCommandLog.STATUS_DRY_RUN,
        )
        payment = self._payment(rem='2700.00', due=self.today - timedelta(days=1))
        row = schedule_block_for_payment_due(payment)
        self.assertEqual(row.status, ScheduledDeviceBlock.STATUS_DONE)
        mock_queue.assert_called()
        args, kwargs = mock_queue.call_args
        self.assertEqual(kwargs.get('action'), DeviceCommandLog.ACTION_BLOCK)

    @patch('members.utils.device_access.queue_device_command')
    def test_execute_skips_when_rem_already_cleared(self, mock_queue):
        payment = self._payment(rem='2700.00', due=self.today - timedelta(days=1))
        # Force a pending row in the past without immediate execute
        ScheduledDeviceBlock.objects.create(
            member=self.member,
            payment=payment,
            kind=ScheduledDeviceBlock.KIND_PAYMENT_DUE,
            scheduled_at=timezone.now() - timedelta(hours=1),
            status=ScheduledDeviceBlock.STATUS_PENDING,
        )
        payment.rem_amount = Decimal('0')
        payment.save(update_fields=['rem_amount'])
        result = execute_pending_scheduled_blocks()
        mock_queue.assert_not_called()
        row = ScheduledDeviceBlock.objects.get(payment=payment, kind=ScheduledDeviceBlock.KIND_PAYMENT_DUE)
        self.assertEqual(row.status, ScheduledDeviceBlock.STATUS_CANCELLED)
        self.assertEqual(result.get('payment_due_skipped', 0) + result.get('skipped', 0) >= 1, True)

    @patch('members.utils.device_access.queue_device_command')
    def test_clearing_dues_unblocks_member(self, mock_queue):
        def _queue(member, **kwargs):
            if kwargs['action'] == DeviceCommandLog.ACTION_BLOCK:
                member.is_device_blocked = True
                member.save(update_fields=['is_device_blocked'])
            elif kwargs['action'] == DeviceCommandLog.ACTION_UNBLOCK:
                member.is_device_blocked = False
                member.save(update_fields=['is_device_blocked'])
            return DeviceCommandLog.objects.create(
                member=member,
                action=kwargs['action'],
                status=DeviceCommandLog.STATUS_DRY_RUN,
            )

        mock_queue.side_effect = _queue
        payment = self._payment(rem='2700.00', due=self.today - timedelta(days=1))
        schedule_block_for_payment_due(payment)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_device_blocked)
        payment.rem_amount = Decimal('0')
        payment.save(update_fields=['rem_amount'])
        sync_payment_due_device_access(payment)
        actions = [c.kwargs['action'] for c in mock_queue.call_args_list]
        self.assertIn(DeviceCommandLog.ACTION_UNBLOCK, actions)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_device_blocked)
        self.assertFalse(
            ScheduledDeviceBlock.objects.filter(
                payment=payment,
                kind=ScheduledDeviceBlock.KIND_PAYMENT_DUE,
                status=ScheduledDeviceBlock.STATUS_PENDING,
            ).exists()
        )
