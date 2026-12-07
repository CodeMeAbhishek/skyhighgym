"""Rebuild AttendanceRecord Present from linked PunchLog (hub / Need follow-up SSOT).

Usage:
    python manage.py sync_attendance_from_punches
    python manage.py sync_attendance_from_punches --days 30 --active-only
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from members.utils.attendance_from_punches import sync_present_from_punches


class Command(BaseCommand):
    help = (
        'Upsert Present attendance days from linked door punches '
        '(last N days; optional active-members-only).'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--days',
            type=int,
            default=30,
            help='Look-back window in days (default 30).',
        )
        parser.add_argument(
            '--active-only',
            action='store_true',
            default=False,
            help='Only members with an active membership covering today.',
        )

    def handle(self, *args, **options):
        days = options['days']
        active_only = options['active_only']
        self.stdout.write(
            f'Syncing Present from PunchLog (days={days}, active_only={active_only})...'
        )
        result = sync_present_from_punches(days=days, active_only=active_only)
        self.stdout.write(
            f"  punches={result['punch_count']} member-days={result['member_day_count']} "
            f"created={result['created']} updated={result['updated']}"
        )
        self.stdout.write(self.style.SUCCESS('Done.'))
