from django.core.management.base import BaseCommand

from members.utils.member_notify import run_birthday_sms


class Command(BaseCommand):
    help = 'Send birthday SMS and birthday email (always-on). Deduped per member per year.'

    def handle(self, *args, **options):
        result = run_birthday_sms()
        self.stdout.write(self.style.SUCCESS(f'Birthday SMS: {result}'))
