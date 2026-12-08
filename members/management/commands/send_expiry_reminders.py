from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from gym_manager.brand import gym_name
from members.models import MemberMembership
from members.utils.mail import send_client_mail
from members.utils.member_email import send_member_notify_email
from members.utils.member_notify import run_birthday_sms, run_due_sms
from members.utils.member_sms import KIND_DUE, context_from_sale
from members.utils.notify_gates import member_email_allowed, owner_email_allowed


class Command(BaseCommand):
    help = (
        'Sends membership due SMS at 15/7/1 days before expiry, 7-day due email, '
        'and birthday notify via notify_gates SSOT; owner digest when owner_email_allowed(expiry).'
    )

    def handle(self, *args, **options):
        today = timezone.now().date()
        # Email digest still uses the 7-day window (SMS covers 15/7/1).
        target_expiry_date = today + timedelta(days=7)
        summary_lines = []
        summary_lines.append(f"Expiry Reminder Run - {today.strftime('%d-%m-%Y')}")
        summary_lines.append("======================================")

        # ── Member due SMS (TextBee) — 15, 7, and 1 days before expiry ─────
        sms_due = run_due_sms()
        summary_lines.append(
            f"Due SMS (15/7/1): sent={sms_due.get('sent', 0)} skipped={sms_due.get('skipped', 0)} "
            f"failed={sms_due.get('failed', 0)}"
        )
        self.stdout.write(self.style.SUCCESS(f"Due SMS: {sms_due}"))

        # ── Birthday SMS ───────────────────────────────────────────────────
        sms_bday = run_birthday_sms()
        summary_lines.append(
            f"Birthday SMS: sent={sms_bday.get('sent', 0)} skipped={sms_bday.get('skipped', 0)} "
            f"failed={sms_bday.get('failed', 0)}"
        )
        self.stdout.write(self.style.SUCCESS(f"Birthday SMS: {sms_bday}"))

        # ── Member due email ───────────────────────────────────────────────
        if not member_email_allowed('expiry'):
            message = (
                'Skipped member emails: notify_gates '
                '(Allow Email and/or Gym Details notify_membership_expiry off).'
            )
            self.stdout.write(self.style.WARNING(message))
            summary_lines.append(message)
        else:
            memberships = (
                MemberMembership.objects.filter(end_date=target_expiry_date)
                .exclude(status=MemberMembership.STATUS_TRANSFERRED)
                .select_related('member', 'package')
            )
            # One email per member (latest matching membership context)
            by_member = {}
            for mship in memberships:
                by_member[mship.member_id] = mship

            if not by_member:
                expiry_label = target_expiry_date.strftime('%d-%m-%Y')
                message = f'No members found expiring on {expiry_label}.'
                self.stdout.write(self.style.SUCCESS(message))
                summary_lines.append(message)
            else:
                expiry_label = target_expiry_date.strftime('%d-%m-%Y')
                self.stdout.write(
                    f'Found {len(by_member)} members expiring on {expiry_label}.'
                )
                summary_lines.append(
                    f'Processing {len(by_member)} members expiring on {expiry_label}.'
                )
                summary_lines.append('--------------------------------------')

                send_count = 0
                fail_count = 0
                successful_sends = []
                failed_sends = []

                for mship in by_member.values():
                    member = mship.member
                    recipient_email = (member.email or '').strip()
                    if '@' not in recipient_email:
                        self.stderr.write(
                            self.style.ERROR(
                                f'Skipping member {member.name} (ID: {member.pk}) — no valid email.'
                            )
                        )
                        fail_count += 1
                        continue

                    ctx = context_from_sale(member, membership=mship)
                    ctx['DUE_DATE'] = ctx.get('END') or target_expiry_date.strftime('%d-%m-%Y')
                    try:
                        ok = send_member_notify_email(
                            member,
                            KIND_DUE,
                            context=ctx,
                            membership=mship,
                        )
                        if ok:
                            self.stdout.write(
                                self.style.SUCCESS(
                                    f'Successfully sent reminder to {member.name} ({recipient_email})'
                                )
                            )
                            successful_sends.append(f'{member.name} ({recipient_email})')
                            send_count += 1
                        else:
                            fail_count += 1
                            failed_sends.append(
                                f'{member.name} ({recipient_email}): email not sent'
                            )
                    except Exception as e:
                        self.stderr.write(
                            self.style.ERROR(
                                f'Failed to send email to {member.name} ({recipient_email}): {e}'
                            )
                        )
                        failed_sends.append(f'{member.name} ({recipient_email}): {e}')
                        fail_count += 1

                summary_lines.append('\nSummary:')
                summary_lines.append(f'- Successful reminders sent: {send_count}')
                summary_lines.append(f'- Failed/Skipped attempts: {fail_count}')

                if successful_sends:
                    summary_lines.append('\nSuccessful Sends:')
                    summary_lines.extend([f'  - {s}' for s in successful_sends])

                if failed_sends:
                    summary_lines.append('\nFailed/Skipped Attempts:')
                    summary_lines.extend([f'  - {f}' for f in failed_sends])

        final_summary = '\n'.join(summary_lines)
        self.stdout.write('\n--- Admin Summary ---')
        self.stdout.write(final_summary)
        self.stdout.write('--- End Admin Summary ---')

        if owner_email_allowed('expiry'):
            self.send_admin_summary(final_summary)
        else:
            self.stdout.write(
                self.style.WARNING(
                    'Skipped owner digest: notify_gates owner_email_allowed(expiry) is off.'
                )
            )

    def send_admin_summary(self, summary_text):
        from members.utils.email_helpers import get_admin_emails

        recipients = get_admin_emails()
        if not recipients:
            self.stderr.write(
                self.style.ERROR('ADMIN_EMAIL not set in settings. Cannot send summary email.')
            )
            return

        subject = (
            f"{gym_name()} Membership Expiry Reminder Report - "
            f"{timezone.now().date().strftime('%d-%m-%Y')}"
        )

        try:
            send_client_mail(
                subject=subject,
                message=summary_text,
                recipient_list=recipients,
                fail_silently=False,
            )
            self.stdout.write(
                self.style.SUCCESS(f'Successfully sent summary report to {recipients}')
            )
        except Exception as e:
            self.stderr.write(
                self.style.ERROR(f'Failed to send summary email to {recipients}: {e}')
            )
