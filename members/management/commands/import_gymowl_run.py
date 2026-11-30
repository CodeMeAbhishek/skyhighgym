"""Import a GymOWl extract RUN_* into SHG."""

from __future__ import annotations

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from members.migration_gymowl.load import import_run
from members.migration_gymowl.normalize import normalize_run
from members.migration_gymowl.validate import validate_run
from members.migration_gymowl.wipe import ledger_counts


class Command(BaseCommand):
    help = 'Normalize/validate/import artifacts/gymowl-extract/RUN_* (use --dry-run first).'

    def add_arguments(self, parser):
        parser.add_argument('--run', required=True, help='Run folder name or absolute path (RUN_...)')
        parser.add_argument('--dry-run', action='store_true', help='Parse + validate only; no DB writes')
        parser.add_argument('--commit', action='store_true', help='Write to DB')
        parser.add_argument('--skip-normalize', action='store_true', help='Reuse existing normalized/')
        parser.add_argument('--allow-nonempty', action='store_true', help='Allow import without empty ledger')

    def handle(self, *args, **options):
        run = Path(options['run'])
        if not run.is_absolute():
            run = Path('artifacts/gymowl-extract') / run
        if not run.is_dir():
            raise CommandError(f'Run dir not found: {run}')

        if not options['dry_run'] and not options['commit']:
            raise CommandError('Pass --dry-run or --commit')

        if not options['skip_normalize']:
            counts = normalize_run(run)
            self.stdout.write(f'Normalized: {counts}')

        report = validate_run(run)
        self.stdout.write(f"Validate ok={report['ok']} counts={report['counts']}")
        for w in report.get('warnings') or []:
            self.stdout.write(self.style.WARNING(f'  warn: {w}'))
        for e in report.get('errors') or []:
            self.stdout.write(self.style.ERROR(f'  err: {e}'))
        if not report['ok'] and options['commit']:
            raise CommandError('Validation failed — fix errors before --commit')

        if options['dry_run']:
            result = import_run(run, dry_run=True)
            self.stdout.write(self.style.SUCCESS(f"Dry-run: {result}"))
            return

        ledger = ledger_counts()
        if not options['allow_nonempty'] and (ledger['members'] or ledger['payments'] or ledger['leads']):
            raise CommandError(
                f'Ledger not empty {ledger}. Run reset_gymowl_staging --yes first '
                f'(or pass --allow-nonempty).'
            )

        result = import_run(run, dry_run=False)
        self.stdout.write(self.style.SUCCESS(f'Import: {result}'))
        self.stdout.write(f'Ledger now: {ledger_counts()}')
