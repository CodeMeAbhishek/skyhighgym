from django.core.management.base import BaseCommand
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils import timezone
from datetime import timedelta
from members.models import Member
from django.conf import settings # Import settings

class Command(BaseCommand):
    help = 'Sends reminder emails to members whose membership expires in exactly 7 days and notifies admin.'

    def handle(self, *args, **options):
        today = timezone.now().date()
        target_expiry_date = today + timedelta(days=7)
        summary_lines = [] # To store summary details for admin email

        expiring_members = Member.objects.filter(membership_end_date=target_expiry_date)

        summary_lines.append(f"Expiry Reminder Run - {today.strftime('%Y-%m-%d')}")
        summary_lines.append("======================================")

        if not expiring_members.exists():
            message = 'No members found expiring on {}.'.format(target_expiry_date)
            self.stdout.write(self.style.SUCCESS(message))
            summary_lines.append(message)
            # Optionally send admin email even if no members found
            # self.send_admin_summary(summary_lines)
            return

        self.stdout.write(f'Found {expiring_members.count()} members expiring on {target_expiry_date}.')
        summary_lines.append(f'Processing {expiring_members.count()} members expiring on {target_expiry_date}.')
        summary_lines.append("--------------------------------------")

        send_count = 0
        fail_count = 0
        successful_sends = []
        failed_sends = []

        # Default from email or fallback
        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')

        for member in expiring_members:
            # Assume contact_info holds the email address
            # Add validation or a dedicated email field in production
            recipient_email = member.contact_info
            if '@' not in recipient_email: # Basic validation
                 self.stderr.write(self.style.ERROR(f'Skipping member {member.name} (ID: {member.pk}) due to invalid contact_info (not an email): {recipient_email}'))
                 fail_count += 1
                 continue

            context = {'member': member}
            try:
                # Render subject and body from the template
                # For simplicity, using a single template file with subject on first line
                email_content = render_to_string('emails/expiry_reminder.txt', context).strip()
                subject_line, email_body = email_content.split('\n', 1) # Split first line as subject

                send_mail(
                    subject=subject_line.replace('Subject: ', '').strip(),
                    message=email_body.strip(),
                    from_email=from_email,
                    recipient_list=[recipient_email],
                    fail_silently=False,
                )
                self.stdout.write(self.style.SUCCESS(f'Successfully sent reminder to {member.name} ({recipient_email})'))
                successful_sends.append(f"{member.name} ({recipient_email})")
                send_count += 1
            except Exception as e:
                self.stderr.write(self.style.ERROR(f'Failed to send email to {member.name} ({recipient_email}): {e}'))
                failed_sends.append(f"{member.name} ({recipient_email}): {e}")
                fail_count += 1

        # Prepare summary for admin
        summary_lines.append("\nSummary:")
        summary_lines.append(f"- Successful reminders sent: {send_count}")
        summary_lines.append(f"- Failed/Skipped attempts: {fail_count}")

        if successful_sends:
            summary_lines.append("\nSuccessful Sends:")
            summary_lines.extend([f"  - {s}" for s in successful_sends])

        if failed_sends:
            summary_lines.append("\nFailed/Skipped Attempts:")
            summary_lines.extend([f"  - {f}" for f in failed_sends])

        final_summary = "\n".join(summary_lines)
        self.stdout.write("\n--- Admin Summary ---")
        self.stdout.write(final_summary)
        self.stdout.write("--- End Admin Summary ---")

        # Send summary email to admin
        self.send_admin_summary(final_summary)

    def send_admin_summary(self, summary_text):
        admin_email = getattr(settings, 'ADMIN_EMAIL', None)
        if not admin_email:
            self.stderr.write(self.style.ERROR("ADMIN_EMAIL not set in settings. Cannot send summary email."))
            return

        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')
        subject = f"Vision Fitness GYM Membership Expiry Reminder Report - {timezone.now().date().strftime('%Y-%m-%d')}"

        try:
            send_mail(
                subject=subject,
                message=summary_text,
                from_email=from_email,
                recipient_list=[admin_email],
                fail_silently=False,
            )
            self.stdout.write(self.style.SUCCESS(f"Successfully sent summary report to {admin_email}"))
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Failed to send summary email to {admin_email}: {e}")) 