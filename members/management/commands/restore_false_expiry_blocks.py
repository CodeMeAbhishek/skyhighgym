"""Restore members wrongly blocked by the same-start-date expiry-sweep bug.

Finds members who are software-blocked while still holding a non-transferred
membership with end_date >= today, and whose "latest by start_date,-pk" row is
not ACTIVE (the buggy pick). Queues UNBLOCK (name + saved face) when live.

Usage:
    py -3 manage.py restore_false_expiry_blocks --dry-run
    py -3 manage.py restore_false_expiry_blocks --live
"""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db.models import OuterRef, Subquery
from django.utils import timezone


class Command(BaseCommand):
    help = 'UNBLOCK members wrongly blocked while still having a live membership.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='List affected members without changing anything.',
        )
        parser.add_argument(
            '--live',
            action='store_true',
            help='Required to apply UNBLOCK (otherwise dry-run).',
        )
        parser.add_argument(
            '--ids',
            type=str,
            default='',
            help='Optional comma-separated member PKs to limit the restore.',
        )

    def handle(self, *args, **options):
        from members.models import DeviceCommandLog, Member, MemberMembership
        from members.utils.device_access import queue_device_command
        from members.utils.punch_ingest import member_should_skip_expiry_block

        dry_run = options['dry_run'] or not options['live']
        today = timezone.localdate()
        id_filter = [int(x) for x in options['ids'].split(',') if x.strip().isdigit()]

        # Same buggy "latest" pick the old sweep used
        latest_id = (
            MemberMembership.all_objects.filter(member_id=OuterRef('pk'))
            .order_by('-start_date', '-pk')
            .values('pk')[:1]
        )
        qs = (
            Member.all_objects.filter(is_device_blocked=True)
            .annotate(buggy_latest_id=Subquery(latest_id))
            .order_by('pk')
        )
        if id_filter:
            qs = qs.filter(pk__in=id_filter)

        affected = []
        # list() — Supabase transaction pooler cannot keep server-side cursors (iterator)
        for member in list(qs):
            if not member_should_skip_expiry_block(member, today, grace_days=0):
                continue
            latest = None
            if member.buggy_latest_id:
                latest = MemberMembership.all_objects.filter(pk=member.buggy_latest_id).first()
            if latest is None:
                continue
            if latest.status == MemberMembership.STATUS_ACTIVE:
                # Blocked for another reason while latest is truly active — leave alone
                continue
            if latest.status == MemberMembership.STATUS_FROZEN:
                continue
            live = (
                MemberMembership.all_objects.filter(
                    member=member,
                    transferred_to__isnull=True,
                    end_date__gte=today,
                )
                .order_by('-end_date', '-pk')
                .first()
            )
            affected.append((member, latest, live))

        self.stdout.write(f'Affected members: {len(affected)} (dry_run={dry_run})')
        restored = 0
        for member, latest, live in affected:
            self.stdout.write(
                f'  #{member.pk} {member.name} reg={member.reg_no} '
                f'picked={latest.pk}/{latest.status}/end={latest.end_date} '
                f'live={getattr(live, "pk", None)}/{getattr(live, "status", None)}/end={getattr(live, "end_date", None)}'
            )
            if dry_run:
                continue
            try:
                queue_device_command(
                    member,
                    action=DeviceCommandLog.ACTION_UNBLOCK,
                    requested_by=None,
                    detail='auto: restore false expiry-sweep block (active sibling membership)',
                )
                restored += 1
            except Exception as exc:
                self.stderr.write(f'  ERROR #{member.pk}: {exc}')

        if dry_run:
            self.stdout.write('Dry-run only. Re-run with --live to UNBLOCK and push to readers.')
        else:
            self.stdout.write(self.style.SUCCESS(f'Restored {restored} members.'))
