"""Expiry auto-block must not pick an expired sibling over an active membership."""

from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase

from members.models import DeviceCommandLog, GymProfileSettings, Member, MemberMembership
from members.utils.punch_ingest import member_should_skip_expiry_block


class ExpiryBlockSweepTests(TestCase):
    def setUp(self):
        gym = GymProfileSettings.load()
        gym.auto_block_on_expiry = True
        gym.allow_push_fingerprint = True
        gym.device_block_grace_days = 0
        gym.save()
        self.today = date.today()

    def test_skip_when_older_pk_expired_but_sibling_still_active(self):
        """Himanshu-style: same start_date, higher pk expired, lower/other pk still active."""
        member = Member.objects.create(
            reg_no='EX1', name='Himanshu Case', phone='+919429702794',
        )
        MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            program_type='GP',
            plan='24M',
            start_date=date(2025, 5, 27),
            end_date=self.today + timedelta(days=176),
            status=MemberMembership.STATUS_ACTIVE,
        )
        MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            program_type='GP',
            plan='3M',
            start_date=date(2025, 5, 27),
            end_date=date(2025, 8, 26),
            status=MemberMembership.STATUS_EXPIRED,
        )
        # Naive "latest by start_date, -pk" would pick the expired row
        naive = (
            MemberMembership.objects.filter(member=member)
            .order_by('-start_date', '-pk')
            .first()
        )
        self.assertEqual(naive.status, MemberMembership.STATUS_EXPIRED)
        self.assertTrue(member_should_skip_expiry_block(member, self.today, grace_days=0))

    def test_do_not_skip_when_all_memberships_expired(self):
        member = Member.objects.create(
            reg_no='EX2', name='Truly Expired', phone='+919800000002',
        )
        MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            program_type='GP',
            plan='1M',
            start_date=self.today - timedelta(days=60),
            end_date=self.today - timedelta(days=10),
            status=MemberMembership.STATUS_EXPIRED,
        )
        self.assertFalse(member_should_skip_expiry_block(member, self.today, grace_days=0))

    @patch('members.utils.device_access.queue_device_command')
    def test_management_command_skips_active_sibling(self, mock_queue):
        from django.core.management import call_command

        member = Member.objects.create(
            reg_no='EX3', name='Keep Open', phone='+919800000003',
        )
        MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            program_type='GP',
            plan='24M',
            start_date=date(2025, 5, 27),
            end_date=self.today + timedelta(days=100),
            status=MemberMembership.STATUS_ACTIVE,
        )
        MemberMembership.objects.create(
            member=member,
            membership_type='Gym',
            program_type='GP',
            plan='3M',
            start_date=date(2025, 5, 27),
            end_date=date(2025, 8, 26),
            status=MemberMembership.STATUS_EXPIRED,
        )
        call_command('block_expired_members')
        mock_queue.assert_not_called()
        member.refresh_from_db()
        self.assertFalse(member.is_device_blocked)
        self.assertFalse(
            DeviceCommandLog.objects.filter(member=member, action=DeviceCommandLog.ACTION_BLOCK).exists()
        )
