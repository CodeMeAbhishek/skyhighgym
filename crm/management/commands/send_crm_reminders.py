from django.core.management.base import BaseCommand

from crm.utils.notify import maybe_run_daily_task_reminders


class Command(BaseCommand):
    help = (
        'Sends CRM task/follow-up reminder digests when task_reminders is enabled. '
        'Normally the app runs this automatically once per day on startup / login; '
        'use --force to send again today.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--force',
            action='store_true',
            help='Send even if digests were already sent today',
        )

    def handle(self, *args, **options):
        result = maybe_run_daily_task_reminders(force=options['force'])
        if result.get('skipped'):
            reason = result.get('reason') or 'skipped'
            self.stdout.write(self.style.WARNING(f'CRM reminders skipped ({reason}).'))
            return

        self.stdout.write(
            self.style.SUCCESS(
                'CRM reminders done: '
                f"assignee digests={result.get('assignee_emails', 0)}, "
                f"admin follow-up digests={result.get('admin_emails', 0)}, "
                f"errors={result.get('errors', 0)}"
            )
        )
