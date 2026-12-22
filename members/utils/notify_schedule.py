"""
When daily member SMS jobs run.

SSOT for birthday vs due clocks. pg_cron expressions are derived here.
Change BIRTHDAY_SMS_HOUR_IST / DUE_SMS_HOUR_IST (or the matching env vars);
do not hardcode 9 AM or midnight in callers.

Whether a message may send stays in notify_gates + SMS_LIVE.
"""
from __future__ import annotations

import os
from datetime import datetime, time, timedelta

from django.conf import settings
from django.utils import timezone

# Defaults: birthday at 00:00 IST (start of the birthday), due reminders at 09:00 IST.
_DEFAULT_BIRTHDAY_HOUR_IST = 0
_DEFAULT_DUE_HOUR_IST = 9
IST_UTC_OFFSET = timedelta(hours=5, minutes=30)


def _hour_from_settings(name: str, default: int) -> int:
    raw = getattr(settings, name, None)
    if raw is None or raw == '':
        raw = os.environ.get(name, str(default))
    hour = int(raw)
    if hour < 0 or hour > 23:
        raise ValueError(f'{name} must be 0-23, got {hour}')
    return hour


def birthday_sms_hour_ist() -> int:
    return _hour_from_settings('BIRTHDAY_SMS_HOUR_IST', _DEFAULT_BIRTHDAY_HOUR_IST)


def due_sms_hour_ist() -> int:
    return _hour_from_settings('DUE_SMS_HOUR_IST', _DEFAULT_DUE_HOUR_IST)


def ist_hour_to_pg_cron(hour_ist: int, minute: int = 0) -> str:
    """pg_cron runs in UTC. IST is UTC+5:30 with no DST."""
    if hour_ist < 0 or hour_ist > 23 or minute < 0 or minute > 59:
        raise ValueError('hour/minute out of range')
    utc_dt = datetime(2026, 1, 1, hour_ist, minute) - IST_UTC_OFFSET
    return f'{utc_dt.minute} {utc_dt.hour} * * *'


def birthday_sms_cron_utc() -> str:
    return ist_hour_to_pg_cron(birthday_sms_hour_ist())


def due_sms_cron_utc() -> str:
    return ist_hour_to_pg_cron(due_sms_hour_ist())


def birthday_sms_sent_today() -> int:
    """Count birthday SMS already accepted today (IST). Does not send."""
    from members.models import MemberSmsLog

    start = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
    end = start + timedelta(days=1)
    return MemberSmsLog.objects.filter(
        kind=MemberSmsLog.KIND_BIRTHDAY,
        sent_at__gte=start,
        sent_at__lt=end,
    ).count()
