from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from members import excel_utils as members_utils  # Import excel utils module (resolved name conflict)
from members.models import BackupSettings # Import BackupSettings

class Command(BaseCommand):
    help = 'Emails the Excel backup if the configured frequency requires it.'

    def handle(self, *args, **options):
        settings = BackupSettings.load() # Get the settings instance
        frequency = settings.backup_frequency
        last_sent = settings.last_backup_sent
        now = timezone.now()

        if frequency == 'NEVER':
            self.stdout.write("Automatic backup emails are disabled (Frequency: NEVER).")
            return

        send_needed = False
        if last_sent is None: # Never sent before
            send_needed = True
            self.stdout.write("Backup never sent before.")
        else:
            if frequency == 'DAILY' and now >= last_sent + timedelta(days=1):
                send_needed = True
                self.stdout.write(f"DAILY backup due (last sent: {last_sent}).")
            elif frequency == 'WEEKLY' and now >= last_sent + timedelta(weeks=1):
                send_needed = True
                self.stdout.write(f"WEEKLY backup due (last sent: {last_sent}).")
            elif frequency == 'MONTHLY':
                # Basic monthly check (roughly 30 days)
                # For precise calendar month logic, dateutil.relativedelta is better
                if now >= last_sent + timedelta(days=30):
                    send_needed = True
                    self.stdout.write(f"MONTHLY backup due (last sent: {last_sent}).")

        if send_needed:
            self.stdout.write("Attempting to email Excel backup...")
            success, message = members_utils.email_excel_backup()

            if success:
                settings.last_backup_sent = now # Update timestamp
                settings.save()
                self.stdout.write(self.style.SUCCESS(f"Backup email process completed: {message}"))
            else:
                self.stderr.write(self.style.ERROR(f"Backup email process failed: {message}"))
        else:
            self.stdout.write(f"Backup email not due yet (Frequency: {frequency}, Last sent: {last_sent}).") 