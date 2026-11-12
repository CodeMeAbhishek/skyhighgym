"""
Phase 0: measure key pages (query count + wall time) as a logged-in user.

Usage (points at whatever DATABASE_URL / SQLite settings resolve to):

  python manage.py measure_web_perf
  python manage.py measure_web_perf --username macwinadmin
"""

from __future__ import annotations

import time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection
from django.test import Client, override_settings


class _QueryCounter:
    def __init__(self):
        self.count = 0

    def __call__(self, execute, sql, params, many, context):
        self.count += 1
        return execute(sql, params, many, context)


class Command(BaseCommand):
    help = 'Measure SQL count and wall time for core member pages'

    def add_arguments(self, parser):
        parser.add_argument('--username', default='', help='User to force-login (default: first superuser)')
        parser.add_argument(
            '--paths',
            default='/members/,/dashboard/',
            help='Comma-separated paths to measure',
        )

    def handle(self, *args, **options):
        User = get_user_model()
        username = (options['username'] or '').strip()
        if username:
            user = User.objects.filter(username=username).first()
            if not user:
                raise CommandError(f'User not found: {username}')
        else:
            user = User.objects.filter(is_superuser=True).order_by('id').first()
            if not user:
                raise CommandError('No superuser found; pass --username')

        client = Client()
        client.force_login(user)

        paths = [p.strip() for p in options['paths'].split(',') if p.strip()]
        host = connection.settings_dict.get('HOST') or 'sqlite'
        self.stdout.write(f'Measuring as {user.username} against {host}')
        self.stdout.write('-' * 60)

        with override_settings(ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1']):
            for path in paths:
                counter = _QueryCounter()
                started = time.perf_counter()
                with connection.execute_wrapper(counter):
                    response = client.get(path)
                elapsed_ms = (time.perf_counter() - started) * 1000
                self.stdout.write(
                    f'{response.status_code:>3}  {elapsed_ms:7.0f}ms  {counter.count:4d} SQL  {path}'
                )

        self.stdout.write('-' * 60)
        self.stdout.write(self.style.SUCCESS('Done. Targets (remote Supabase): list pages ideally < 20 SQL, < 3000ms.'))
