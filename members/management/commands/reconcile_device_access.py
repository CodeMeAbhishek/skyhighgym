"""
Reconcile SHG device flags with reader rosters.

Usage:
    py -3 manage.py reconcile_device_access --dry-run
    py -3 manage.py reconcile_device_access --live
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Delete blocked members still on readers; push active members missing from a door.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Count work without queueing commands.',
        )
        parser.add_argument(
            '--live',
            action='store_true',
            help='Queue commands (also requires DEVICE_COMMANDS_LIVE=True).',
        )

    def handle(self, *args, **options):
        from members.utils.device_reconcile import reconcile_device_access

        dry_run = bool(options['dry_run']) or not bool(options['live'])
        result = reconcile_device_access(dry_run=dry_run)
        blocked = result['blocked']
        missing = result['missing']
        mode = 'DRY-RUN' if dry_run else 'LIVE'
        self.stdout.write(
            f'[{mode}] blocked_on_reader members={blocked["queued_members"]} '
            f'commands={blocked["queued_commands"]} | '
            f'missing_on_door members={missing["queued_members"]} '
            f'commands={missing["queued_commands"]}'
        )
