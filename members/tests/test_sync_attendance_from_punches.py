"""Present AttendanceRecord rebuild from linked PunchLog (Need follow-up SSOT)."""

from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from members.models import (
    AttendanceRecord,
    Member,
    MemberMembership,
    MembershipPackage,
    PunchLog,
)
from members.utils.attendance_from_punches import sync_present_from_punches


class SyncAttendanceFromPunchesTests(TestCase):
    def setUp(self):
        today = timezone.localdate()
        pkg = MembershipPackage.objects.create(
            name='Sync Pkg',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
            base_rate=Decimal('1000'),
            rack_rate=Decimal('1000'),
            is_active=True,
        )
        self.member = Member.objects.create(
            reg_no='SYNC1',
            name='Linked Active',
            phone='+919700004444',
            first_name='Linked',
            last_name='Active',
        )
        MemberMembership.objects.create(
            member=self.member,
            package=pkg,
            plan='Monthly',
            membership_type='Gym',
            start_date=today - timedelta(days=60),
            end_date=today + timedelta(days=30),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.when = timezone.now() - timedelta(days=3)

    def test_creates_present_from_linked_punch(self):
        PunchLog.objects.create(
            device_sn='SN1',
            pin='9700004444',
            punched_at=self.when,
            member=self.member,
            verify_type=15,
        )
        day = timezone.localtime(self.when).date()
        self.assertFalse(
            AttendanceRecord.objects.filter(member=self.member, date=day).exists()
        )

        result = sync_present_from_punches(days=30, active_only=True)

        self.assertEqual(result['created'], 1)
        rec = AttendanceRecord.objects.get(member=self.member, date=day)
        self.assertEqual(rec.status, AttendanceRecord.STATUS_PRESENT)
        self.assertIn('punch', (rec.notes or '').lower())

    def test_idempotent_second_run_skips_existing(self):
        PunchLog.objects.create(
            device_sn='SN1',
            pin='9700004444',
            punched_at=self.when,
            member=self.member,
        )
        sync_present_from_punches(days=30, active_only=True)
        result = sync_present_from_punches(days=30, active_only=True)
        self.assertEqual(result['created'], 0)
        self.assertGreaterEqual(result.get('unchanged', 0), 1)
        self.assertEqual(
            AttendanceRecord.objects.filter(member=self.member).count(),
            1,
        )

    def test_skips_unmapped_punches(self):
        PunchLog.objects.create(
            device_sn='SN1',
            pin='9999888877',
            punched_at=self.when,
            member=None,
        )
        result = sync_present_from_punches(days=30, active_only=True)
        self.assertEqual(result['punch_count'], 0)
        self.assertEqual(AttendanceRecord.objects.count(), 0)
