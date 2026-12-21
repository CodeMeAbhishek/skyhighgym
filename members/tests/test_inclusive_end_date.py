"""Membership end dates are inclusive: one day before the next anniversary."""

from datetime import date

from django.test import SimpleTestCase, TestCase

from members.models import MembershipPackage
from members.utils.membership_dates import end_date_for_duration, end_date_for_plan


class InclusiveEndDateTests(SimpleTestCase):
    def test_monthly_ends_the_day_before_the_same_date_next_month(self):
        self.assertEqual(end_date_for_duration(date(2026, 1, 15), 1, 'months'), date(2026, 2, 14))
        self.assertEqual(end_date_for_duration(date(2026, 12, 12), 1, 'MONTHS'), date(2027, 1, 11))

    def test_quarterly_matches_gymowl_invoice_sample(self):
        # GymOWl invoice: start 27-11-2026, 3 months, end 26-02-2027
        self.assertEqual(end_date_for_duration(date(2026, 11, 27), 3, 'months'), date(2027, 2, 26))

    def test_days_weeks_and_addon(self):
        self.assertEqual(end_date_for_duration(date(2026, 1, 15), 1, 'days'), date(2026, 1, 15))
        self.assertEqual(end_date_for_duration(date(2026, 1, 15), 7, 'days'), date(2026, 1, 21))
        self.assertEqual(end_date_for_duration(date(2026, 1, 15), 4, 'weeks'), date(2026, 2, 11))
        self.assertEqual(
            end_date_for_duration(date(2026, 1, 15), 1, 'months', add_on_days=5),
            date(2026, 2, 19),
        )

    def test_legacy_plan_labels(self):
        start = date(2026, 1, 15)
        self.assertEqual(end_date_for_plan('Monthly', start), date(2026, 2, 14))
        self.assertEqual(end_date_for_plan('Quarterly', start), date(2026, 4, 14))
        self.assertEqual(end_date_for_plan('Annual', start), date(2027, 1, 14))
        self.assertEqual(end_date_for_plan('1 Day', start), date(2026, 1, 15))
        self.assertEqual(end_date_for_plan('Custom', start, 2), date(2026, 3, 14))


class PackageComputeEndDateTests(TestCase):
    def test_package_compute_end_date_is_inclusive(self):
        pkg = MembershipPackage(
            name='Monthly General',
            duration_value=1,
            duration_unit=MembershipPackage.UNIT_MONTHS,
        )
        start = date(2026, 1, 15)
        self.assertEqual(pkg.compute_end_date(start), date(2026, 2, 14))
        self.assertEqual(pkg.compute_end_date(start, add_on_days=5), date(2026, 2, 19))
