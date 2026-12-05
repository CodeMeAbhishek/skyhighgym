"""
Send a one-off test SMS via TextBee (Android SIM gateway).

Setup (once):
  1. Create account at https://textbee.dev and verify email
  2. Install APK: https://textbee.dev/download
  3. Connect phone (Sign in with textbee)
  4. Dashboard → Generate API Key
  5. Add to .env:
       TEXTBEE_API_KEY=your_key_here
       # optional: TEXTBEE_DEVICE_ID=...

Usage:
  py -3 manage.py send_textbee_test --to +9198XXXXXXXX
  py -3 manage.py send_textbee_test --to 98XXXXXXXX --message "SHG TextBee test"
"""

from django.core.management.base import BaseCommand, CommandError

from members.utils.textbee import send_sms, textbee_configured


class Command(BaseCommand):
    help = 'Send a test SMS through TextBee (requires TEXTBEE_API_KEY + online Android phone).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--to',
            required=True,
            help='Recipient mobile (+91… or 10-digit Indian number).',
        )
        parser.add_argument(
            '--message',
            default='Sky High Gym TextBee test — if you got this, SMS gateway works.',
            help='SMS body text.',
        )
        parser.add_argument(
            '--device-id',
            default='',
            help='Optional TextBee deviceId (default device if omitted).',
        )

    def handle(self, *args, **options):
        if not textbee_configured():
            raise CommandError(
                'TEXTBEE_API_KEY is missing. Sign up at textbee.dev, connect your Android phone, '
                'create an API key, then add TEXTBEE_API_KEY=... to .env and restart.'
            )

        to = (options['to'] or '').strip()
        message = (options['message'] or '').strip()
        device_id = (options['device_id'] or '').strip() or None

        self.stdout.write(f'Sending TextBee test to {to!r} …')
        result = send_sms(to, message, device_id=device_id)
        if not result.ok:
            raise CommandError(result.message)

        self.stdout.write(self.style.SUCCESS(result.message))
        if result.batch_id:
            self.stdout.write(f'smsBatchId: {result.batch_id}')
        self.stdout.write(
            'Open https://textbee.dev/dashboard — confirm status moves to sent/delivered. '
            'Keep the gateway phone unlocked/online with SMS permission.'
        )
