"""Wipe SHG test/business data before GymOWl import (preserve login users)."""

from __future__ import annotations

import shutil
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from members.migration_gymowl.wipe import ledger_counts, wipe_business_data


class Command(BaseCommand):
    help = 'Reset SHG business/test data for GymOWl migration (keeps auth users).'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true', help='Skip confirmation')
        parser.add_argument('--backup', action='store_true', help='Copy sqlite DB before wipe')
        parser.add_argument('--keep-packages', action='store_true', help='Unused; packages always wiped')

    def handle(self, *args, **options):
        before = ledger_counts()
        self.stdout.write(f'Before: {before}')

        if options['backup']:
            db = settings.DATABASES['default']
            name = db.get('NAME')
            if name and Path(str(name)).is_file():
                src = Path(str(name))
                dest = src.with_suffix(src.suffix + '.pre_gymowl_bak')
                shutil.copy2(src, dest)
                self.stdout.write(self.style.SUCCESS(f'Backup: {dest}'))

        if not options['yes']:
            confirm = input('Type YES to wipe business/test data (logins kept): ').strip()
            if confirm != 'YES':
                raise CommandError('Aborted.')

        deleted = wipe_business_data()
        for k, v in deleted.items():
            self.stdout.write(f'  {k}: {v}')

        after = ledger_counts()
        self.stdout.write(f'After: {after}')
        if after['members'] or after['payments'] or after['leads']:
            raise CommandError(f'Ledger not empty after wipe: {after}')
        self.stdout.write(self.style.SUCCESS('Staging reset OK — ready for import_gymowl_run'))
