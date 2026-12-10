"""Remap imported GYM##### reg nos → A-series; backfill client_id + device maps from phone."""

from __future__ import annotations

import re

from django.core.management.base import BaseCommand
from django.db import transaction

from members.models import DeviceUserMapping, Member, RegNoSeries
from members.utils.device_mapping import ensure_member_device_mapping
from members.utils.phone import terminal_pin
from members.utils.reg_no_series import format_reg_no


def _gym_suffix(reg: str) -> int:
    m = re.search(r'(\d+)$', reg or '')
    return int(m.group(1)) if m else 0


def _phone_client_id(phone: str | None) -> str:
    try:
        return terminal_pin(phone) or ''
    except ValueError:
        return ''


class Command(BaseCommand):
    help = (
        'Fix GymOWl import: remap GYM… Reg Nos to A1…An, backfill client_id from phone, '
        'ensure DeviceUserMapping (Door PIN). Does not set reg_no = phone.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Report only; no DB writes')
        parser.add_argument(
            '--skip-device-maps',
            action='store_true',
            help='Skip DeviceUserMapping ensure',
        )

    def handle(self, *args, **options):
        dry = bool(options['dry_run'])
        skip_maps = bool(options['skip_device_maps'])

        gym_members = list(
            Member.all_objects.filter(reg_no__iregex=r'^GYM[0-9]+$').order_by('id')
        )
        gym_members.sort(key=lambda m: (_gym_suffix(m.reg_no), m.pk))
        self.stdout.write(f'GYM-style reg_no members: {len(gym_members)}')

        remapped = 0
        client_filled = 0
        maps_made = 0
        skipped_phone = 0
        collisions = []

        def _run():
            nonlocal remapped, client_filled, maps_made, skipped_phone

            if gym_members and not dry:
                for m in gym_members:
                    Member.all_objects.filter(pk=m.pk).update(reg_no=f'__TMP{m.pk}')

            n = 1
            for m in gym_members:
                while True:
                    candidate = format_reg_no('A', n)
                    taken = (
                        Member.all_objects.filter(reg_no__iexact=candidate)
                        .exclude(pk=m.pk)
                        .exists()
                    )
                    if dry:
                        # On dry-run, treat earlier planned A{n} as taken
                        planned = {format_reg_no('A', i) for i in range(1, n)}
                        taken = taken or candidate in planned
                    if not taken:
                        break
                    collisions.append(candidate)
                    n += 1
                old = m.reg_no
                if dry and remapped < 5:
                    self.stdout.write(f'  would remap {old} → {candidate} (pk={m.pk})')
                elif not dry:
                    Member.all_objects.filter(pk=m.pk).update(reg_no=candidate)
                    m.reg_no = candidate
                remapped += 1
                n += 1

            max_a = n - 1 if remapped else 0
            if remapped and not dry:
                series, _ = RegNoSeries.objects.select_for_update().get_or_create(
                    key='A',
                    defaults={'next_number': 1},
                )
                series.next_number = max(int(series.next_number or 1), max_a + 1)
                series.save(update_fields=['next_number', 'updated_at'])
                self.stdout.write(f'RegNoSeries A.next_number → {series.next_number}')
            elif remapped and dry:
                self.stdout.write(f'  would set RegNoSeries A.next_number ≥ {max_a + 1}')

            for m in Member.all_objects.iterator():
                pin = _phone_client_id(m.phone)
                if not pin:
                    if m.phone:
                        skipped_phone += 1
                    continue
                if (m.client_id or '').strip() != pin:
                    client_filled += 1
                    if dry and client_filled <= 5:
                        self.stdout.write(
                            f'  would set client_id={pin} for pk={m.pk} reg={m.reg_no}'
                        )
                    elif not dry:
                        Member.all_objects.filter(pk=m.pk).update(client_id=pin)
                        m.client_id = pin

                if skip_maps:
                    continue
                if dry:
                    maps_made += 1
                    continue
                mapping = ensure_member_device_mapping(
                    m,
                    device_user_id=pin,
                    source=DeviceUserMapping.SOURCE_MIGRATION,
                )
                if mapping:
                    maps_made += 1

        if dry:
            _run()
        else:
            with transaction.atomic():
                _run()

        self.stdout.write(self.style.SUCCESS(
            f'remapped={remapped} client_id_filled={client_filled} '
            f'device_maps={maps_made} skipped_bad_phone={skipped_phone} '
            f'a_collisions={len(set(collisions))} dry_run={dry}'
        ))
