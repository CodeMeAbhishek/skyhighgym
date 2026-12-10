"""Remove GymOWl import/audit lines from payment & membership notes (keep real comments)."""

from django.core.management.base import BaseCommand
from django.db import transaction

from members.models import MemberMembership, PaymentHistory
from members.utils.gymowl_notes import strip_gymowl_audit_notes


def _needs_strip(notes: str | None) -> bool:
    if not notes:
        return False
    low = notes.lower()
    return (
        'gymowl' in low
        or '[delta-import]' in low
        or '[import]' in low
        or '[gymowl-dues-reconcile' in low
    )


class Command(BaseCommand):
    help = (
        'Strip GymOWl / import audit lines from PaymentHistory.notes and '
        'MemberMembership.notes. Keeps Sale type / Closed by / free-text lines.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--apply',
            action='store_true',
            help='Write changes (default is dry-run).',
        )

    def handle(self, *args, **options):
        apply = bool(options['apply'])
        pay_changed = mem_changed = 0

        with transaction.atomic():
            for pay in PaymentHistory.all_objects.exclude(notes='').exclude(notes__isnull=True).iterator():
                if not _needs_strip(pay.notes):
                    continue
                cleaned = strip_gymowl_audit_notes(pay.notes)
                if cleaned == (pay.notes or '').strip():
                    continue
                pay_changed += 1
                if apply:
                    pay.notes = cleaned
                    pay.save(update_fields=['notes'])

            for mm in MemberMembership.all_objects.exclude(notes='').exclude(notes__isnull=True).iterator():
                if not _needs_strip(mm.notes):
                    continue
                cleaned = strip_gymowl_audit_notes(mm.notes)
                if cleaned == (mm.notes or '').strip():
                    continue
                mem_changed += 1
                if apply:
                    mm.notes = cleaned
                    mm.save(update_fields=['notes'])

            if not apply:
                transaction.set_rollback(True)

        mode = 'APPLIED' if apply else 'DRY-RUN'
        self.stdout.write(
            self.style.SUCCESS(
                f'{mode}: payments={pay_changed}, memberships={mem_changed}'
            )
        )
        if not apply:
            self.stdout.write('Re-run with --apply to write.')
