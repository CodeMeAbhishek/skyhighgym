"""Apply notify_schedule clocks to Supabase pg_cron. Never prints the webhook token."""
from __future__ import annotations

import re

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from members.utils.notify_schedule import birthday_sms_cron_utc, due_sms_cron_utc

_EXPIRY_JOB = 'shg-expiry-reminders'
_BIRTHDAY_JOB = 'shg-birthday-wishes'
_TOKEN_RE = re.compile(
    r'/members/internal/cron/([0-9a-f]+)/(?:expiry-reminders|birthday-wishes)/'
)


class Command(BaseCommand):
    help = (
        'Sync pg_cron jobs from notify_schedule: due reminders and birthday wishes. '
        'Does not print the cron token.'
    )

    def handle(self, *args, **options):
        if connection.vendor != 'postgresql':
            raise CommandError('sync_notify_cron needs Postgres / Supabase pg_cron.')

        token = _token_from_existing_jobs()
        if not token:
            raise CommandError('Could not read cron token from existing pg_cron jobs.')

        due_sql = _http_post_sql(token, 'expiry-reminders')
        birthday_sql = _http_post_sql(token, 'birthday-wishes')
        _upsert_job(_EXPIRY_JOB, due_sms_cron_utc(), due_sql)
        _upsert_job(_BIRTHDAY_JOB, birthday_sms_cron_utc(), birthday_sql)
        self.stdout.write(
            self.style.SUCCESS(
                f'{_EXPIRY_JOB} {due_sms_cron_utc()} UTC; '
                f'{_BIRTHDAY_JOB} {birthday_sms_cron_utc()} UTC'
            )
        )


def _token_from_existing_jobs() -> str:
    with connection.cursor() as cursor:
        cursor.execute(
            'SELECT command FROM cron.job WHERE jobname IN (%s, %s)',
            [_EXPIRY_JOB, _BIRTHDAY_JOB],
        )
        for (command,) in cursor.fetchall():
            match = _TOKEN_RE.search(command or '')
            if match:
                return match.group(1)
    return ''


def _http_post_sql(token: str, slug: str) -> str:
    url = f'https://app.skyhighgym.fitness/members/internal/cron/{token}/{slug}/'
    return (
        "SELECT net.http_post(\n"
        f"  url := '{url}',\n"
        "  headers := '{\"Content-Type\": \"application/json\"}'::jsonb,\n"
        "  body := '{}'::jsonb,\n"
        "  timeout_milliseconds := 120000\n"
        ");"
    )


def _upsert_job(name: str, schedule: str, command: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute('SELECT jobid FROM cron.job WHERE jobname = %s', [name])
        row = cursor.fetchone()
        if row:
            cursor.execute(
                'SELECT cron.alter_job(%s, schedule := %s, command := %s)',
                [row[0], schedule, command],
            )
        else:
            cursor.execute(
                'SELECT cron.schedule(%s, %s, %s)',
                [name, schedule, command],
            )
