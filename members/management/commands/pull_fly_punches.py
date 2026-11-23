"""Pull ATTLOG punches queued on Fly into the local gym DB."""

from django.core.management.base import BaseCommand

from members.utils.punch_pull import fly_pull_configured, pull_once, start_background_puller, stop_background_puller


class Command(BaseCommand):
    help = 'Pull pending punches from Fly ADMS into local Skyhigh (device stays on Fly).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--loop',
            action='store_true',
            help='Keep polling until Ctrl+C (uses PUNCH_FLY_PULL_INTERVAL_SECONDS).',
        )
        parser.add_argument(
            '--once',
            action='store_true',
            help='Single pull then exit (default if --loop not set).',
        )

    def handle(self, *args, **options):
        if not fly_pull_configured():
            self.stderr.write(
                self.style.ERROR(
                    'Configure PUNCH_FLY_BASE_URL and PUNCH_WEBHOOK_TOKEN in .env '
                    '(and PUNCH_FLY_PULL_ENABLED=True).'
                )
            )
            return

        if options.get('loop'):
            self.stdout.write(self.style.SUCCESS('Starting Fly punch pull loop…'))
            start_background_puller()
            try:
                import time
                while True:
                    time.sleep(3600)
            except KeyboardInterrupt:
                stop_background_puller()
                self.stdout.write('Stopped.')
            return

        result = pull_once()
        self.stdout.write(str(result))
        if not result.get('ok') and result.get('error'):
            self.stderr.write(self.style.ERROR(result['error']))
