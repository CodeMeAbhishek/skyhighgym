"""Backfill unmapped PunchLog rows that now have a resolvable DeviceUserMapping.

Usage:
    python manage.py backfill_unmapped_punches          # dry-run (shows what would change)
    python manage.py backfill_unmapped_punches --apply  # actually fix them

Uses bulk DB operations to minimise round-trips to remote Supabase.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Count
from django.utils import timezone
from zoneinfo import ZoneInfo

from members.models import AttendanceIngestEvent, AttendanceRecord, MemberMembership, PunchLog
from members.utils.punch_ingest import find_member_by_pin, _app_tz, _attendance_note

IST = ZoneInfo('Asia/Kolkata')


def _has_active_membership(member_id: int, date, memberships_by_member: dict) -> bool:
    for m in memberships_by_member.get(member_id, []):
        if (
            m.start_date <= date <= m.end_date
            and not m.transferred_to_id
            and not m.is_suspended
        ):
            return True
    return False


class Command(BaseCommand):
    help = 'Link unmapped PunchLog rows to members where a mapping/phone now exists.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply',
            action='store_true',
            default=False,
            help='Actually apply changes (default is dry-run).',
        )

    def handle(self, *args, **options):
        apply = options['apply']
        mode = 'APPLY' if apply else 'DRY-RUN'
        self.stdout.write(f'[{mode}] Scanning unmapped PunchLog rows...\n')

        # --- Step 1: resolve each unique PIN to a member (one lookup per PIN) ---
        unmapped_pins = (
            PunchLog.all_objects.filter(member__isnull=True)
            .values('pin')
            .annotate(c=Count('id'))
            .order_by('-c')
        )

        pin_to_member = {}   # pin -> Member
        unknown_pins = []

        for row in unmapped_pins:
            pin = row['pin']
            count = row['c']
            member = find_member_by_pin(pin)
            if member:
                pin_to_member[pin] = member
                self.stdout.write(
                    f'  {"WILL FIX" if apply else "WOULD FIX"} PIN {pin}: '
                    f'{count} punch(es) → {member.first_name} {member.last_name} (#{member.id})'
                )
            else:
                unknown_pins.append((pin, count))

        fixable_punches_total = sum(
            PunchLog.all_objects.filter(member__isnull=True, pin=p).count()
            for p in pin_to_member
        ) if pin_to_member else 0

        self.stdout.write(
            f'\n[{mode}] {"Fixing" if apply else "Would fix"} '
            f'{fixable_punches_total} punch(es) across {len(pin_to_member)} PIN(s).'
        )

        if not apply:
            self.stdout.write('\nRe-run with --apply to actually link these punches.')
            self._print_unknown(unknown_pins)
            return

        if not pin_to_member:
            self.stdout.write('Nothing to fix.')
            self._print_unknown(unknown_pins)
            return

        # --- Step 2: load all affected punches in one query ---
        punches = list(
            PunchLog.all_objects.filter(
                member__isnull=True,
                pin__in=pin_to_member.keys(),
            ).select_related('ingest_event')
        )

        self.stdout.write(f'Loaded {len(punches)} PunchLog rows. Applying...')

        with transaction.atomic():
            # 2a. Bulk-update PunchLog.member
            for p in punches:
                p.member = pin_to_member[p.pin]
            PunchLog.all_objects.bulk_update(punches, ['member'])
            self.stdout.write(f'  PunchLog.member updated ({len(punches)} rows)')

            # 2b. Bulk-update AttendanceIngestEvent where linked
            ingest_ids_by_member: dict[int, list[int]] = defaultdict(list)
            for p in punches:
                if p.ingest_event_id:
                    ingest_ids_by_member[p.member_id].append(p.ingest_event_id)

            total_ingest_updated = 0
            for member_id, ids in ingest_ids_by_member.items():
                updated = AttendanceIngestEvent.objects.filter(pk__in=ids).update(
                    member_id=member_id,
                    match_state=AttendanceIngestEvent.MATCH_MAPPED,
                )
                total_ingest_updated += updated
            self.stdout.write(f'  AttendanceIngestEvent updated ({total_ingest_updated} rows)')

            # 2c. Build AttendanceRecord upserts (one per member per date)
            # Group punches by (member_id, date)
            app_tz = _app_tz()
            record_key: dict[tuple, PunchLog] = {}  # (member_id, date) -> latest punch
            for p in punches:
                day = timezone.localtime(p.punched_at, app_tz).date()
                key = (p.member_id, day)
                if key not in record_key or p.punched_at > record_key[key].punched_at:
                    record_key[key] = p

            # Prefetch memberships for affected members to avoid N+1
            member_ids = {p.member_id for p in punches}
            memberships = list(
                MemberMembership.all_objects.filter(member_id__in=member_ids)
            )
            memberships_by_member: dict[int, list] = defaultdict(list)
            for m in memberships:
                memberships_by_member[m.member_id].append(m)

            ar_created = ar_updated = 0
            for (member_id, day), punch in record_key.items():
                active = _has_active_membership(member_id, day, memberships_by_member)
                note = _attendance_note(punch.punched_at, punch.verify_type, expired=not active)
                _, created = AttendanceRecord.all_objects.update_or_create(
                    member_id=member_id,
                    date=day,
                    defaults={
                        'status': AttendanceRecord.STATUS_PRESENT,
                        'marked_by': None,
                        'notes': note,
                        'ingest_event': punch.ingest_event,
                    },
                )
                if created:
                    ar_created += 1
                else:
                    ar_updated += 1

            self.stdout.write(
                f'  AttendanceRecord: {ar_created} created, {ar_updated} updated'
            )

        self.stdout.write(self.style.SUCCESS(
            f'\n✓ Done. Linked {len(punches)} punch(es) across {len(pin_to_member)} PIN(s).'
        ))
        self._print_unknown(unknown_pins)

    def _print_unknown(self, unknown_pins):
        if not unknown_pins:
            return
        self.stdout.write(
            f'\nStill truly unknown — {len(unknown_pins)} PIN(s), '
            f'{sum(c for _, c in unknown_pins)} punch(es) (need manual link in UI):'
        )
        for pin, count in unknown_pins:
            self.stdout.write(f'  PIN {pin}: {count} punch(es)')
