"""
Send WhatsApp membership reminders + birthdays (desk / EXE daily job).

Covers Gym (GP) and Personal Programme (PP) by default.

Prefer letting the EXE run this automatically on startup. Manual:

  python manage.py send_whatsapp_expiry_reminders
  python manage.py send_whatsapp_expiry_reminders --force
"""

from django.core.management.base import BaseCommand

from members.utils.whatsapp import whatsapp_api_ready
from members.utils.whatsapp_jobs import (
    maybe_run_whatsapp_daily,
    run_birthday_wishes,
    run_expiry_reminders,
)


class Command(BaseCommand):
    help = (
        'Send WhatsApp expiry reminders (30/15/0) for Gym + PP, and birthday wishes. '
        'Normally the desk EXE runs this once per day automatically.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='List matches without calling WhatsApp (expiry only).',
        )
        parser.add_argument(
            '--gym-only',
            action='store_true',
            help='Only Gym (GP) memberships (default: Gym + Personal Programme).',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Run even if the daily job already claimed today.',
        )
        parser.add_argument(
            '--birthdays-only',
            action='store_true',
            help='Only send birthday wishes.',
        )
        parser.add_argument(
            '--reminders-only',
            action='store_true',
            help='Only send expiry reminders (skip birthday pass).',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        gym_only = options['gym_only']
        force = options['force']
        birthdays_only = options['birthdays_only']
        reminders_only = options['reminders_only']

        if dry_run:
            from datetime import timedelta

            from django.utils import timezone

            from members.models import MemberMembership
            from members.utils.whatsapp_jobs import stage_for_days_left

            today = timezone.localdate()
            qs = MemberMembership.all_objects.filter(
                end_date__gte=today - timedelta(days=2),
                end_date__lte=today + timedelta(days=30),
            ).select_related('member')
            if gym_only:
                qs = qs.filter(membership_type='Gym')
            self.stdout.write(f'[dry-run] candidates in catch-up window: {qs.count()}')
            for membership in qs:
                days_left = (membership.end_date - today).days if membership.end_date else None
                stage = stage_for_days_left(days_left) if days_left is not None else None
                if stage is None:
                    continue
                m = membership.member
                self.stdout.write(
                    f'  would send stage {stage} (days_left={days_left}) → '
                    f'{m.name} ({membership.membership_type}) ({m.phone or "no phone"})'
                )
            return

        if not whatsapp_api_ready():
            self.stderr.write(
                self.style.ERROR(
                    'WhatsApp API not ready. Set WHATSAPP_ENABLED + ACCESS_TOKEN '
                    '+ PHONE_NUMBER_ID in .env'
                )
            )
            return

        if birthdays_only:
            result = run_birthday_wishes()
            self.stdout.write(self.style.SUCCESS(f'Birthdays: {result}'))
            return

        if reminders_only or gym_only:
            result = run_expiry_reminders(gym_only=gym_only)
            self.stdout.write(self.style.SUCCESS(f'Reminders: {result}'))
            if reminders_only:
                return
            birthday = run_birthday_wishes()
            self.stdout.write(self.style.SUCCESS(f'Birthdays: {birthday}'))
            return

        out = maybe_run_whatsapp_daily(force=force)
        style = self.style.SUCCESS if out.get('ran') else self.style.WARNING
        self.stdout.write(style(f"WhatsApp daily job: {out.get('reason')} → {out}"))
