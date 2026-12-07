"""Collect dues: renew-style payment capture linked to invoice + biometric sync."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from members.models import (
    DeviceCommandLog,
    GymProfileSettings,
    Member,
    MemberMembership,
    PaymentHistory,
    ScheduledDeviceBlock,
)
from members.utils.collect_dues import apply_dues_collection, dues_summary, pending_dues_qs
from members.utils.scheduled_blocks import schedule_block_for_payment_due

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class CollectDuesHelperTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.allow_push_fingerprint = True
        gym.auto_block_on_expiry = True
        gym.device_block_grace_days = 0
        gym.save()
        self.today = timezone.localdate()
        self.user = User.objects.create_superuser('dues_owner', 'dues@test.com', 'pass')
        self.member = Member.objects.create(
            reg_no='CDUE1',
            name='Dues Member',
            phone='+919800002222',
            first_name='Dues',
            last_name='Member',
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
        self.original = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=self.today - timedelta(days=5),
            amount=Decimal('1000.00'),
            rem_amount=Decimal('500.00'),
            rem_amount_due_date=self.today - timedelta(days=1),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/TEST/1',
        )

    def test_pending_and_summary(self):
        lines = list(pending_dues_qs(self.member))
        self.assertEqual(len(lines), 1)
        summary = dues_summary(lines)
        self.assertEqual(summary['total'], Decimal('500.00'))
        self.assertEqual(summary['lines'][0]['invoice'], 'SHGF/TEST/1')

    @patch('members.utils.scheduled_blocks.sync_payment_due_device_access')
    def test_apply_links_receipt_to_same_period_and_clears_rem(self, mock_sync):
        result = apply_dues_collection(
            member=self.member,
            pending=[self.original],
            amount=Decimal('500.00'),
            payment_date=self.today,
            payment_method='UPI',
            extras={'upi_or_ref': 'upi-ref-9'},
            notes='Front desk collect',
            created_by=self.user,
        )
        self.assertEqual(result['total_collected'], Decimal('500.00'))
        self.assertEqual(len(result['created']), 1)
        receipt = result['created'][0]
        self.assertEqual(receipt.period_id, self.membership.pk)
        self.assertEqual(receipt.payment_type, 'GYM')
        self.assertEqual(receipt.payment_method, 'UPI')
        self.assertEqual(receipt.upi_or_ref, 'upi-ref-9')
        self.assertEqual(receipt.rem_amount, Decimal('0'))
        self.assertEqual(receipt.clears_payment_id, self.original.pk)
        self.assertIn('SHGF/TEST/1', receipt.notes)
        self.original.refresh_from_db()
        self.assertEqual(self.original.rem_amount, Decimal('0'))
        self.assertIsNone(self.original.rem_amount_due_date)
        self.assertEqual(self.original.balance_receipts.count(), 1)
        mock_sync.assert_called_once()
        self.assertEqual(mock_sync.call_args[0][0].pk, self.original.pk)

    @patch('members.utils.scheduled_blocks.sync_payment_due_device_access')
    def test_partial_fifo_leaves_rem_on_original(self, mock_sync):
        result = apply_dues_collection(
            member=self.member,
            pending=[self.original],
            amount=Decimal('200.00'),
            payment_date=self.today,
            payment_method='CASH',
            extras={},
            notes='',
            created_by=self.user,
        )
        self.assertEqual(result['total_collected'], Decimal('200.00'))
        self.original.refresh_from_db()
        self.assertEqual(self.original.rem_amount, Decimal('300.00'))
        mock_sync.assert_called_once()

    @patch('members.utils.device_access.queue_device_command')
    def test_full_clear_cancels_payment_due_and_unblocks(self, mock_queue):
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
        schedule_block_for_payment_due(self.original)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_device_blocked)

        apply_dues_collection(
            member=self.member,
            pending=[self.original],
            amount=Decimal('500.00'),
            payment_date=self.today,
            payment_method='CASH',
            extras={},
            notes='',
            created_by=self.user,
        )
        actions = [c.kwargs['action'] for c in mock_queue.call_args_list]
        self.assertIn(DeviceCommandLog.ACTION_UNBLOCK, actions)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_device_blocked)
        self.assertFalse(
            ScheduledDeviceBlock.objects.filter(
                payment=self.original,
                kind=ScheduledDeviceBlock.KIND_PAYMENT_DUE,
                status=ScheduledDeviceBlock.STATUS_PENDING,
            ).exists()
        )


@override_settings(SECURE_SSL_REDIRECT=False)
class CollectDuesViewTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.user = User.objects.create_superuser('dues_view', 'duesview@test.com', 'pass')
        self.client = Client()
        self.client.force_login(self.user)
        self.member = Member.objects.create(
            reg_no='CDUE2',
            name='View Dues',
            phone='+919800003333',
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
        self.original = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=self.today,
            amount=Decimal('2000.00'),
            rem_amount=Decimal('750.00'),
            rem_amount_due_date=self.today + timedelta(days=3),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/TEST/2',
        )
        self.url = reverse('members:collect_member_dues', kwargs={'pk': self.member.pk})

    def test_get_shows_payment_capture_form(self):
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('Collect dues', html)
        self.assertIn('SHGF/TEST/2', html)
        self.assertIn('Payment mode', html)
        self.assertIn('Outstanding balance', html)

    @patch('members.utils.scheduled_blocks.sync_payment_due_device_access')
    def test_post_records_method_and_links_period(self, mock_sync):
        resp = self.client.post(self.url, {
            'payment_date': self.today.isoformat(),
            'amount': '750.00',
            'rem_amount': '0',
            'payment_method': 'UPI',
            'upi_or_ref': 'abc123',
            'notes': 'Collected at desk',
            'next': reverse('members:member_profile_section', kwargs={'pk': self.member.pk, 'section': 'payments'}),
        })
        self.assertEqual(resp.status_code, 302)
        self.original.refresh_from_db()
        self.assertEqual(self.original.rem_amount, Decimal('0'))
        receipt = (
            PaymentHistory.objects.filter(member=self.member)
            .exclude(pk=self.original.pk)
            .order_by('-pk')
            .first()
        )
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt.period_id, self.membership.pk)
        self.assertEqual(receipt.payment_type, 'GYM')
        self.assertEqual(receipt.payment_method, 'UPI')
        self.assertEqual(receipt.amount, Decimal('750.00'))
        self.assertEqual(receipt.clears_payment_id, self.original.pk)
        mock_sync.assert_called()

        payments = reverse(
            'members:member_profile_section',
            kwargs={'pk': self.member.pk, 'section': 'payments'},
        )
        html = self.client.get(payments).content.decode()
        self.assertIn('vs SHGF/TEST/2', html)
        self.assertIn('DUE PAID', html)

    def test_profile_cta_is_get_link(self):
        payments = reverse('members:member_profile_section', kwargs={'pk': self.member.pk, 'section': 'payments'})
        html = self.client.get(payments).content.decode()
        self.assertIn(f'href="{self.url}?panel=1', html)
        self.assertIn('Collect dues ₹750', html)
        self.assertNotIn('onsubmit="return confirm(', html)

    @patch('members.utils.scheduled_blocks.sync_payment_due_device_access')
    @patch('members.utils.member_notify.schedule_notify_after_sale')
    def test_post_schedules_balance_notify_via_ssot(self, mock_notify, mock_sync):
        resp = self.client.post(self.url, {
            'payment_date': self.today.isoformat(),
            'amount': '750.00',
            'rem_amount': '0',
            'payment_method': 'CASH',
            'notes': '',
            'next': reverse(
                'members:member_profile_section',
                kwargs={'pk': self.member.pk, 'section': 'payments'},
            ),
        })
        self.assertEqual(resp.status_code, 302)
        mock_notify.assert_called_once()
        kwargs = mock_notify.call_args.kwargs
        self.assertEqual(kwargs.get('kind'), 'balance')
        self.assertIsNotNone(kwargs.get('payment'))
        self.assertEqual(kwargs['payment'].amount, Decimal('750.00'))


@override_settings(SECURE_SSL_REDIRECT=False)
class CollectDuesPermissionUiTests(TestCase):
    """Access Control collect_dues: hide CTAs + server 403 when role denied."""

    def setUp(self):
        from members.enhanced_permissions import seed_job_role_roles
        from members.models import Role, UserRole

        seed_job_role_roles()
        self.today = timezone.localdate()
        self.staff = User.objects.create_user(
            'dues_staff', 'dues_staff@test.com', 'pass', is_staff=True
        )
        role, _ = Role.objects.get_or_create(
            name='Dues Denied Desk',
            defaults={
                'permissions': {
                    'Member': {'view': True, 'change': True},
                    'PaymentHistory': {
                        'view': True,
                        'add': True,
                        'change': True,
                        'collect_dues': False,
                    },
                },
            },
        )
        role.permissions = {
            'Member': {'view': True, 'change': True},
            'PaymentHistory': {
                'view': True,
                'add': True,
                'change': True,
                'collect_dues': False,
            },
        }
        role.save(update_fields=['permissions'])
        UserRole.objects.get_or_create(user=self.staff, role=role, defaults={'is_active': True})
        UserRole.objects.filter(user=self.staff, role=role).update(is_active=True)

        self.member = Member.objects.create(
            reg_no='CDUE3',
            name='No Dues CTA',
            phone='+919800004444',
            email='nodues@example.com',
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
        self.original = PaymentHistory.objects.create(
            member=self.member,
            period=self.membership,
            payment_date=self.today,
            amount=Decimal('1000.00'),
            rem_amount=Decimal('400.00'),
            rem_amount_due_date=self.today + timedelta(days=2),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/TEST/3',
        )
        self.client = Client()
        self.client.force_login(self.staff)
        self.url = reverse('members:collect_member_dues', kwargs={'pk': self.member.pk})

    def test_collect_dues_hidden_on_payments_when_denied(self):
        from members.enhanced_permissions import has_model_permission

        self.assertFalse(has_model_permission(self.staff, 'PaymentHistory', 'collect_dues'))
        payments = reverse(
            'members:member_profile_section',
            kwargs={'pk': self.member.pk, 'section': 'payments'},
        )
        html = self.client.get(payments).content.decode()
        self.assertNotIn('Collect dues ₹', html)
        self.assertNotIn(self.url, html)

    def test_collect_dues_post_forbidden_when_denied(self):
        resp = self.client.post(self.url, {
            'payment_date': self.today.isoformat(),
            'amount': '400.00',
            'rem_amount': '0',
            'payment_method': 'CASH',
            'notes': '',
        })
        self.assertEqual(resp.status_code, 403)
        self.original.refresh_from_db()
        self.assertEqual(self.original.rem_amount, Decimal('400.00'))

    def test_access_control_matrix_lists_collect_dues(self):
        owner = User.objects.create_superuser('dues_ac', 'dues_ac@test.com', 'pass')
        self.client.force_login(owner)
        resp = self.client.get(reverse('members:access_control'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('Collect Dues', html)
        self.assertIn('collect_dues', html)
