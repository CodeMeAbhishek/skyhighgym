from django.core.management.base import BaseCommand

from members.utils.expiry_reminders import run_expiry_reminders_job


class Command(BaseCommand):
    help = (
        'Sends membership due SMS at 15/7/1 days before expiry and 7-day due email; '
        'owner digest when owner_email_allowed(expiry). Birthday wishes use send_birthday_wishes.'
    )

    def handle(self, *args, **options):
        def write(msg: str) -> None:
            if msg.startswith('Due SMS:') or msg.startswith('Birthday SMS:'):
                self.stdout.write(self.style.SUCCESS(msg))
            elif 'Skipped' in msg or 'notify_gates' in msg:
                self.stdout.write(self.style.WARNING(msg))
            elif 'Failed' in msg or 'no valid email' in msg:
                self.stderr.write(self.style.ERROR(msg))
            elif 'Successfully sent' in msg:
                self.stdout.write(self.style.SUCCESS(msg))
            else:
                self.stdout.write(msg)

        run_expiry_reminders_job(write=write)