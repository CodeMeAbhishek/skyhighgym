"""
Create members from real device PINs (phones) and backfill last-N-days attendance.

Usage:
  python manage.py seed_punch_members --limit 25 --days 30
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.db.models import Count
from django.utils import timezone

from members.models import AttendanceRecord, DeviceUserMapping, Member, MemberMembership, PunchLog
from members.utils.device_mapping import ensure_member_device_mapping
from members.utils.phone import normalize_member_phone


SKIP_PINS = frozenset({
    '9123456780',  # local test
    '9999888877',  # local test
})


def _next_reg_no() -> str:
    from django.db.models import IntegerField
    from django.db.models.functions import Cast

    numeric = Member.all_objects.filter(reg_no__regex=r'^[0-9]+$')
    if numeric.exists():
        highest = (
            numeric.annotate(n=Cast('reg_no', IntegerField()))
            .order_by('-n')
            .first()
        )
        n = int(highest.reg_no) + 1
    else:
        n = 1
    while Member.all_objects.filter(reg_no=str(n)).exists():
        n += 1
    return str(n)


def _max_streak(present_dates: set) -> int:
    if not present_dates:
        return 0
    ordered = sorted(present_dates)
    best = cur = 1
    for i in range(1, len(ordered)):
        if (ordered[i] - ordered[i - 1]).days == 1:
            cur += 1
            best = max(best, cur)
        else:
            cur = 1
    return best


class Command(BaseCommand):
    help = 'Seed members from device punch PINs and backfill attendance calendar.'

    def add_arguments(self, parser):
        parser.add_argument('--limit', type=int, default=25, help='Max members to create/update')
        parser.add_argument('--days', type=int, default=30, help='Attendance window days')

    def handle(self, *args, **options):
        limit = max(1, min(int(options['limit']), 50))
        days = max(7, min(int(options['days']), 90))
        today = timezone.localdate()
        window_start = today - timedelta(days=days - 1)
        tz_now = timezone.now()
        punched_since = tz_now - timedelta(days=days)

        from django.db.models.functions import TruncDate

        ranked = list(
            PunchLog.all_objects.filter(punched_at__gte=punched_since)
            .exclude(pin='')
            .values('pin')
            .annotate(
                punch_count=Count('id'),
                day_count=Count(TruncDate('punched_at'), distinct=True),
            )
            .order_by('-day_count', '-punch_count')
        )

        phones = []
        for row in ranked:
            pin = str(row['pin']).strip()
            if not (pin.isdigit() and len(pin) == 10):
                continue
            if pin in SKIP_PINS:
                continue
            phones.append(pin)
            if len(phones) >= limit:
                break

        created = updated = 0
        for idx, pin in enumerate(phones, start=1):
            try:
                phone_e164 = normalize_member_phone(pin)
            except ValueError:
                continue
            member = Member.all_objects.filter(phone=phone_e164).first()
            if member:
                if not (member.name or '').strip() or member.name.startswith('Member '):
                    # keep Pratik / human names; refresh generic labels
                    if member.name.startswith('Member ') or not member.name:
                        member.name = f'Member {pin[-4:]}'
                        member.save(update_fields=['name'])
                updated += 1
            else:
                name = f'Member {pin[-4:]}'
                member = Member.all_objects.create(
                    reg_no=_next_reg_no(),
                    name=name,
                    phone=phone_e164,
                )
                created += 1

            ensure_member_device_mapping(
                member,
                device_user_id=pin,
                source=DeviceUserMapping.SOURCE_MIGRATION,
            )

            # Ensure a covering GP membership so attendance desk lists them
            has_cover = MemberMembership.all_objects.filter(
                member=member,
                membership_type='Gym',
                program_type='GP',
                start_date__lte=today,
                end_date__gte=today,
                transferred_to__isnull=True,
            ).exists()
            if not has_cover:
                MemberMembership.all_objects.create(
                    member=member,
                    membership_type='Gym',
                    plan='Monthly',
                    program_type='GP',
                    start_date=window_start,
                    end_date=today + timedelta(days=60),
                    notes='Auto from eSSL punch import',
                )

            # Link punches
            PunchLog.all_objects.filter(pin=pin).update(member=member)

            present_days = set()
            start_dt = timezone.make_aware(datetime.combine(window_start, time.min))
            for dt in PunchLog.all_objects.filter(
                member=member,
                punched_at__gte=start_dt,
            ).values_list('punched_at', flat=True):
                local = timezone.localtime(dt).date()
                if window_start <= local <= today:
                    present_days.add(local)

            d = window_start
            while d <= today:
                if d in present_days:
                    AttendanceRecord.all_objects.update_or_create(
                        member=member,
                        date=d,
                        defaults={
                            'status': AttendanceRecord.STATUS_PRESENT,
                            'marked_by': None,
                            'notes': 'biometric',
                        },
                    )
                else:
                    AttendanceRecord.all_objects.update_or_create(
                        member=member,
                        date=d,
                        defaults={
                            'status': AttendanceRecord.STATUS_ABSENT,
                            'marked_by': None,
                            'notes': 'no punch',
                        },
                    )
                d += timedelta(days=1)

            streak = _max_streak(present_days)
            self.stdout.write(
                f'{idx:02d}. {member.reg_no} {member.name} {phone_e164} '
                f'present_days={len(present_days)} max_streak={streak}'
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'Done. created={created} updated={updated} target={len(phones)} window={days}d'
            )
        )
