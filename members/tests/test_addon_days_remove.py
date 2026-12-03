"""Remove add-on must not strip GymOWl-imported baseline days from end_date."""

from datetime import date, timedelta

from django.test import TestCase

from members.membership_addon import apply_addon_days, imported_addon_baseline, remove_addon_days
from members.models import Member, MemberMembership


class AddonDaysRemoveBaselineTests(TestCase):
    def setUp(self):
        self.member = Member.objects.create(
            reg_no='ADDON1', name='Addon Case', phone='+919800009999',
        )
        # GymOWl import: end already includes 48 add-on days; counter mirrors that.
        self.base_end = date(2026, 11, 9)
        self.membership = MemberMembership.objects.create(
            member=self.member,
            membership_type='Gym',
            program_type='GP',
            plan='Custom',
            start_date=date(2026, 8, 10),
            end_date=self.base_end,
            add_on_days=48,
            status=MemberMembership.STATUS_EXPIRED,
            notes='GymOWl membership 1\nAdd-on days (imported): 48',
        )

    def test_imported_baseline_parsed(self):
        self.assertEqual(imported_addon_baseline(self.membership), 48)

    def test_remove_only_strips_shg_applied_days(self):
        apply_addon_days(self.membership, 50, unit='days')
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.end_date, date(2026, 12, 29))
        self.assertEqual(self.membership.add_on_days, 98)

        result = remove_addon_days(self.membership)
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.end_date, self.base_end)
        self.assertEqual(self.membership.add_on_days, 48)
        self.assertEqual(result['after']['days_removed'], 50)
        self.assertEqual(result['after']['add_on_days'], 48)

    def test_remove_when_only_imported_is_noop_on_end_date(self):
        result = remove_addon_days(self.membership)
        self.membership.refresh_from_db()
        self.assertEqual(self.membership.end_date, self.base_end)
        self.assertEqual(self.membership.add_on_days, 48)
        self.assertEqual(result['after']['days_removed'], 0)
