from django.core.management.base import BaseCommand

from crm.bootstrap import ensure_crm_defaults


class Command(BaseCommand):
    help = 'Set up initial CRM data (lead sources, statuses, and settings)'

    def handle(self, *args, **options):
        self.stdout.write('Setting up CRM system...')
        result = ensure_crm_defaults(force_check=True)
        self.stdout.write(
            f"Sources created: {result['sources']}, "
            f"Statuses created: {result['statuses']}, "
            f"Settings updated: {result['settings_updated']}"
        )
        self.stdout.write(self.style.SUCCESS('CRM setup completed successfully!'))
