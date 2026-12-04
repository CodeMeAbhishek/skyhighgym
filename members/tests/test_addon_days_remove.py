"""Remove add-on must not strip GymOWl-imported baseline days from end_date."""

from datetime import date, timedelta

from django.test import TestCase

from members.membership_addon import (
    apply_addon_days,
    imported_addon_baseline,
    membership_remark_for_display,
    remove_addon_days,
)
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

    def test_remark_ui_hides_addon_logs_keeps_last_other_line(self):
        apply_addon_days(self.membership, 50, unit='days', remark='promo')
        self.membership.refresh_from_db()
        # Full notes still logged (import + add-on line).
        self.assertIn('Add-on days (imported): 48', self.membership.notes)
        self.assertIn('Add-on +50 day', self.membership.notes)
        # UI shows only last non–add-on line.
        self.assertEqual(
            membership_remark_for_display(self.membership.notes),
            'GymOWl membership 1',
        )

    def test_remark_ui_empty_when_only_addon_logs(self):
        self.assertEqual(
            membership_remark_for_display(
                'Add-on days (imported): 48\n'
                'Add-on +10 days (10 calendar days) → end 2026-11-19.\n'
                'Removed add-on days (10). End date → 2026-11-09.'
            ),
            '',
        )

    def test_remark_ui_last_non_addon_change(self):
        notes = (
            'GymOWl membership 1\n'
            'Add-on +5 days (5 calendar days) → end 2026-11-14.\n'
            'Upgraded from A → B; credit ₹100.'
        )
        self.assertEqual(
            membership_remark_for_display(notes),
            'Upgraded from A → B; credit ₹100.',
        )
