from django.core.management.base import BaseCommand

from members.utils.membership_freeze import process_due_freezes


class Command(BaseCommand):
    help = (
        'Activate scheduled membership freezes and auto-unfreeze when planned '
        'end date is reached (extends end_date by days frozen).'
    )

    def handle(self, *args, **options):
        result = process_due_freezes()
        self.stdout.write(
            self.style.SUCCESS(
                f"Freeze job {result['date']}: "
                f"activated={result['activated']} ended={result['ended']}"
            )
        )
