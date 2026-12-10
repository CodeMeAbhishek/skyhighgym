"""
Desk / EXE daily WhatsApp jobs (expiry reminders + birthdays).

Runs inside the app — no Windows Task Scheduler required. Claimed once per
local calendar day via WhatsAppDailyJobState.
"""

from __future__ import annotations

import logging
import threading
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)

_scheduler_started = False
_scheduler_lock = threading.Lock()


def _test_phone_allowlist() -> set[str] | None:
    """
    If WHATSAPP_TEST_PHONES is set, return normalized digits for allowlist.
    None = no restriction (live).
    """
    raw = (getattr(settings, 'WHATSAPP_TEST_PHONES', '') or '').strip()
    if not raw:
        return None
    from members.utils.whatsapp import normalize_india_phone

    allowed: set[str] = set()
    for part in raw.replace(';', ',').split(','):
        part = part.strip()
        if not part:
            continue
        try:
            allowed.add(normalize_india_phone(part))
        except ValueError:
            digits = ''.join(c for c in part if c.isdigit())
            if digits:
                allowed.add(digits)
    return allowed or None


def _phone_allowed_for_auto(raw_phone) -> bool:
    allow = _test_phone_allowlist()
    if allow is None:
        return True
    if not raw_phone:
        return False
    try:
        from members.utils.whatsapp import normalize_india_phone
        return normalize_india_phone(raw_phone) in allow
    except ValueError:
        digits = ''.join(c for c in str(raw_phone) if c.isdigit())
        return digits in allow


def stage_for_days_left(days_left: int) -> int | None:
    """
    Catch-up windows (so missing an exact day still sends on next open):

      stage 30 → 16..30 days left  (e.g. open on day 29 after missing day 30)
      stage 15 → 1..15 days left
      stage 0  → 0..-2 days left   (expiry day + 2-day grace if desk was closed)
    """
    if 16 <= days_left <= 30:
        return 30
    if 1 <= days_left <= 15:
        return 15
    if -2 <= days_left <= 0:
        return 0
    return None


def run_expiry_reminders(*, gym_only: bool = False) -> dict[str, int]:
    """
    Send 30 / 15 / 0-day WhatsApp reminders for Gym (GP) and PP.

    Uses catch-up windows: if the desk was closed on the exact stage day,
    the next open still sends that stage once (logged in WhatsAppReminderLog).
    """
    from members.models import MemberMembership, WhatsAppReminderLog
    from members.utils.whatsapp import send_membership_reminder, whatsapp_api_ready

    result = {'sent': 0, 'skipped': 0, 'failed': 0}
    if not whatsapp_api_ready():
        result['skipped'] = -1
        return result

    today = timezone.localdate()
    # Memberships that could fall in any catch-up window (end_date from today-2 .. today+30)
    qs = (
        MemberMembership.all_objects.filter(
            end_date__gte=today - timedelta(days=2),
            end_date__lte=today + timedelta(days=30),
        )
        .select_related('member')
    )
    if gym_only:
        qs = qs.filter(membership_type='Gym')

    for membership in qs:
        member = membership.member
        if not getattr(member, 'phone', None) or not membership.end_date:
            result['skipped'] += 1
            continue
        if not _phone_allowed_for_auto(member.phone):
            result['skipped'] += 1
            continue

        days_left = (membership.end_date - today).days
        stage = stage_for_days_left(days_left)
        if stage is None:
            result['skipped'] += 1
            continue

        stage_key = str(stage)
        if WhatsAppReminderLog.objects.filter(
            membership=membership, stage=stage_key
        ).exists():
            result['skipped'] += 1
            continue

        send_result = send_membership_reminder(
            member, membership=membership, stage=stage
        )
        if not send_result.ok:
            logger.warning(
                'WhatsApp expiry reminder failed for %s: %s',
                member.pk,
                send_result.message,
            )
            result['failed'] += 1
            continue

        try:
            WhatsAppReminderLog.objects.create(
                member=member,
                membership=membership,
                stage=stage_key,
                message_id=send_result.message_id or '',
            )
        except IntegrityError:
            result['skipped'] += 1
            continue
        result['sent'] += 1

    return result


def run_birthday_wishes() -> dict[str, int]:
    """Send birthday WhatsApp to members whose DOB is today (once per year)."""
    from members.models import Member, WhatsAppBirthdayLog
    from members.utils.whatsapp import send_birthday_wish, whatsapp_api_ready

    result = {'sent': 0, 'skipped': 0, 'failed': 0}
    if not whatsapp_api_ready():
        result['skipped'] = -1
        return result

    today = timezone.localdate()
    year = today.year
    # Match month/day; include Feb 29 birthdays on Feb 28 in non-leap years
    dob_q = Q(dob__month=today.month, dob__day=today.day)
    if today.month == 2 and today.day == 28 and (year % 4 != 0 or (year % 100 == 0 and year % 400 != 0)):
        dob_q = dob_q | Q(dob__month=2, dob__day=29)

    qs = (
        Member.all_objects.filter(dob_q)
        .exclude(Q(phone__isnull=True) | Q(phone=''))
        .exclude(whatsapp_birthdays__year=year)
    )

    for member in qs:
        if not _phone_allowed_for_auto(member.phone):
            result['skipped'] += 1
            continue
        send_result = send_birthday_wish(member)
        if not send_result.ok:
            logger.warning(
                'WhatsApp birthday failed for %s: %s',
                member.pk,
                send_result.message,
            )
            result['failed'] += 1
            continue
        try:
            WhatsAppBirthdayLog.objects.create(
                member=member,
                year=year,
                message_id=send_result.message_id or '',
            )
        except IntegrityError:
            result['skipped'] += 1
            continue
        result['sent'] += 1

    return result


def maybe_run_whatsapp_daily(*, force: bool = False) -> dict[str, Any]:
    """
    Run expiry + birthday WhatsApp jobs at most once per local calendar day.
    Safe to call on EXE startup, login, or from a background timer.
    """
    from members.models import WhatsAppDailyJobState
    from members.utils.whatsapp import whatsapp_api_ready

    out: dict[str, Any] = {
        'ran': False,
        'skipped': True,
        'reason': '',
        'expiry': {},
        'birthday': {},
    }

    if getattr(settings, 'IS_ON_RENDER', False):
        out['reason'] = 'render_uses_cron'
        return out

    if not whatsapp_api_ready() and not force:
        out['reason'] = 'whatsapp_not_ready'
        return out

    # Test phase: skip auto blast on desk open (manual invoice/reminder buttons still work)
    if not force and not getattr(settings, 'WHATSAPP_AUTO_DAILY', False):
        out['reason'] = 'auto_daily_disabled'
        return out

    try:
        with transaction.atomic():
            state, _ = WhatsAppDailyJobState.objects.select_for_update().get_or_create(pk=1)
            today = timezone.localdate()
            last = state.last_run_at
            if (
                not force
                and last
                and timezone.localtime(last).date() >= today
            ):
                out['reason'] = 'already_ran_today'
                return out
            state.last_run_at = timezone.now()
            state.save(update_fields=['last_run_at', 'updated_at'])
    except Exception:
        logger.exception('WhatsApp daily job claim failed')
        out['reason'] = 'claim_failed'
        return out

    try:
        expiry = run_expiry_reminders()
        birthday = run_birthday_wishes()
        out.update(
            {
                'ran': True,
                'skipped': False,
                'reason': 'sent',
                'expiry': expiry,
                'birthday': birthday,
            }
        )
        logger.info(
            'WhatsApp daily job: expiry=%s birthday=%s',
            expiry,
            birthday,
        )
        return out
    except Exception:
        logger.exception('WhatsApp daily job failed')
        out['ran'] = True
        out['skipped'] = False
        out['reason'] = 'send_failed'
        return out


def start_whatsapp_daily_scheduler(*, interval_seconds: int = 3600) -> bool:
    """
    Background thread (EXE): re-check daily WhatsApp jobs while the app is open.
    Idempotent — safe to call more than once.
    """
    global _scheduler_started
    with _scheduler_lock:
        if _scheduler_started:
            return False
        _scheduler_started = True

    def _loop():
        # First pass shortly after startup (run_app may also call maybe_run).
        while True:
            try:
                maybe_run_whatsapp_daily()
            except Exception:
                logger.exception('WhatsApp scheduler tick failed')
            threading.Event().wait(interval_seconds)

    t = threading.Thread(target=_loop, name='whatsapp-daily', daemon=True)
    t.start()
    logger.info('WhatsApp daily scheduler started (every %ss)', interval_seconds)
    return True
