"""
Daily cron: block biometric device access for members whose membership has expired.

Usage:
    py -3 manage.py block_expired_members [--dry-run]

Skips:
    - Members with no phone (no terminal_pin)
    - Members already blocked (is_device_blocked=True)
    - Members whose latest membership is still ACTIVE or FROZEN
    - Members within the grace period (device_block_grace_days)

Run on Render: add a cron job for 19:00 UTC (00:30 IST) daily.
"""

from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Block device access for members with expired memberships.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be blocked without making changes.',
        )

    def handle(self, *args, **options):
        from members.models import DeviceCommandLog, GymProfileSettings, Member, MemberMembership
        from members.utils.device_access import device_commands_live, queue_device_command
        from members.utils.scheduled_blocks import execute_pending_scheduled_blocks

        dry_run = options['dry_run']
        gym = GymProfileSettings.load()

        if not gym.auto_block_on_expiry or not gym.allow_push_fingerprint:
            self.stdout.write(
                'auto_block_on_expiry or allow_push_fingerprint is disabled — skipping.'
            )
            return

        # Layer 3: fire any pre-scheduled blocks that are due
        sched_result = execute_pending_scheduled_blocks(dry_run=dry_run)
        self.stdout.write(
            f'Scheduled blocks: executed={sched_result["executed"]} skipped={sched_result["skipped"]}'
        )

        grace_days = gym.device_block_grace_days or 0
        cutoff = timezone.now().date() - timedelta(days=grace_days)

        # Members not already blocked, with a phone
        candidates = Member.objects.filter(
            is_device_blocked=False,
            phone__isnull=False,
        ).exclude(phone='')

        blocked = 0
        skipped_active = 0
        skipped_frozen = 0
        skipped_no_pin = 0

        for member in candidates.iterator():
            if not member.terminal_pin:
                skipped_no_pin += 1
                continue

            # Check latest membership (refresh so edited past end_dates become EXPIRED)
            latest = (
                MemberMembership.objects.filter(member=member)
                .order_by('-start_date', '-pk')
                .first()
            )

            if latest is None:
                # Never had a membership — skip (nothing to expire)
                skipped_active += 1
                continue
            latest.refresh_status(save=True)
            if latest.status == MemberMembership.STATUS_ACTIVE:
                skipped_active += 1
                continue
            elif latest.status == MemberMembership.STATUS_FROZEN:
                skipped_frozen += 1
                continue
            elif latest.end_date and latest.end_date >= cutoff:
                # Within grace period
                skipped_active += 1
                continue

            if dry_run:
                self.stdout.write(f'  [dry-run] Would block: {member.name} (#{member.pk}) PIN={member.terminal_pin}')
            else:
                try:
                    queue_device_command(
                        member,
                        action=DeviceCommandLog.ACTION_BLOCK,
                        requested_by=None,
                        detail='auto: membership expired',
                    )
                    blocked += 1
                except Exception as exc:
                    self.stderr.write(f'  Error blocking member #{member.pk}: {exc}')

        mode = '[DRY RUN] ' if dry_run else ''
        live = device_commands_live()
        self.stdout.write(
            f'{mode}block_expired_members done: blocked={blocked} '
            f'skipped_active={skipped_active} skipped_frozen={skipped_frozen} '
            f'skipped_no_pin={skipped_no_pin} '
            f'live_commands={live} grace_days={grace_days}'
        )
