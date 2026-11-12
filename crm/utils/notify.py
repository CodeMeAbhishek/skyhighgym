"""CRM notification helpers (staff via system SMTP, lead ack via client SMTP)."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth.models import User
from django.template.loader import render_to_string
from django.utils import timezone

from gym_manager.brand import gym_name
from members.utils.email_helpers import get_admin_emails
from members.utils.mail import (
    client_from_email,
    send_client_email_message,
    send_system_mail,
)

from crm.models import CRMSettings, LeadFollowUp, LeadTask
from crm.user_choices import assignable_users_queryset

logger = logging.getLogger(__name__)


def crm_settings():
    return CRMSettings.get_settings()


def _parse_subject_body(rendered: str):
    content = (rendered or '').strip()
    if '\n' not in content:
        return content.replace('Subject: ', '').strip(), ''
    subject_line, body = content.split('\n', 1)
    return subject_line.replace('Subject: ', '').strip(), body.strip()


def _is_valid_email(value: str | None) -> bool:
    return bool(value and '@' in value.strip())


def _staff_recipient_emails(user: User | None = None) -> list[str]:
    """Prefer assignee email when they are assignable staff; else admin emails."""
    assignable_ids = set(assignable_users_queryset().values_list('id', flat=True))
    if user and user.id in assignable_ids and _is_valid_email(user.email):
        return [user.email.strip()]
    return list(get_admin_emails() or [])


def _client_smtp_ready() -> bool:
    from members.utils.mail import client_email_ready
    return client_email_ready()


def _send_staff_template(template_name: str, context: dict, recipients: list[str]) -> bool:
    if not recipients:
        logger.warning('CRM staff notify skipped: no recipients for %s', template_name)
        return False
    try:
        subject, body = _parse_subject_body(render_to_string(template_name, context))
        send_system_mail(
            subject=subject,
            message=body,
            recipient_list=recipients,
            fail_silently=False,
        )
        return True
    except Exception:
        logger.exception('Failed CRM staff email via %s to %s', template_name, recipients)
        return False


def notify_lead_assigned(lead, assignee=None) -> bool:
    """Email assignee (or admins) when a lead is assigned. System SMTP."""
    settings_obj = crm_settings()
    if not settings_obj.email_notifications:
        return False

    assignee = assignee or lead.assigned_to
    if not assignee:
        return False

    recipients = _staff_recipient_emails(assignee)
    return _send_staff_template(
        'emails/lead_assigned.txt',
        {
            'lead': lead,
            'assignee': assignee,
            'gym': {'name': gym_name()},
        },
        recipients,
    )


def notify_task_assigned(task) -> bool:
    """Email task assignee when a task is created. System SMTP."""
    settings_obj = crm_settings()
    if not settings_obj.email_notifications:
        return False

    assignee = task.assigned_to
    if not assignee:
        return False

    recipients = _staff_recipient_emails(assignee)
    return _send_staff_template(
        'emails/task_assigned.txt',
        {
            'task': task,
            'lead': task.lead,
            'assignee': assignee,
            'gym': {'name': gym_name()},
        },
        recipients,
    )


def notify_lead_received(lead) -> bool:
    """Acknowledge new lead via client SMTP when lead has an email."""
    settings_obj = crm_settings()
    if not settings_obj.email_notifications:
        return False

    email = (lead.email or '').strip()
    if not _is_valid_email(email):
        return False

    if not _client_smtp_ready():
        logger.info(
            'CRM lead acknowledgment skipped for %s: client SMTP not configured',
            lead.lead_id,
        )
        return False

    try:
        subject, body = _parse_subject_body(
            render_to_string(
                'emails/lead_acknowledgment.txt',
                {'lead': lead, 'gym': {'name': gym_name()}},
            )
        )
        send_client_email_message(subject=subject, body=body, to=[email])
        return True
    except Exception:
        logger.exception('Failed CRM lead acknowledgment to %s', email)
        return False


def send_task_reminder_digest() -> dict:
    """
    Send daily digests for due/overdue tasks and follow-ups due today.
    Returns counts: {assignee_emails, admin_emails, skipped}.
    """
    result = {'assignee_emails': 0, 'admin_emails': 0, 'skipped': False, 'errors': 0}
    settings_obj = crm_settings()
    if not settings_obj.task_reminders:
        result['skipped'] = True
        return result

    today = timezone.localdate()
    day_start = timezone.make_aware(datetime.combine(today, time.min))
    day_end = day_start + timedelta(days=1)

    open_statuses = ['PENDING', 'IN_PROGRESS']
    tasks = (
        LeadTask.objects.filter(status__in=open_statuses, due_date__isnull=False)
        .filter(due_date__lt=day_end)
        .select_related('lead', 'assigned_to')
        .order_by('due_date')
    )

    by_assignee: dict[int, list] = defaultdict(list)
    for task in tasks:
        if task.assigned_to_id:
            by_assignee[task.assigned_to_id].append(task)

    for user_id, user_tasks in by_assignee.items():
        user = user_tasks[0].assigned_to
        recipients = _staff_recipient_emails(user)
        ok = _send_staff_template(
            'emails/daily_task_digest.txt',
            {
                'assignee': user,
                'tasks': user_tasks,
                'follow_ups': [],
                'today': today,
                'gym': {'name': gym_name()},
                'digest_type': 'tasks',
            },
            recipients,
        )
        if ok:
            result['assignee_emails'] += 1
        else:
            result['errors'] += 1

    follow_ups = (
        LeadFollowUp.objects.filter(
            completed=False,
            scheduled_date__gte=day_start,
            scheduled_date__lt=day_end,
        )
        .select_related('lead', 'created_by')
        .order_by('scheduled_date')
    )
    follow_ups = list(follow_ups)
    if follow_ups:
        admin_recipients = list(get_admin_emails() or [])
        ok = _send_staff_template(
            'emails/daily_task_digest.txt',
            {
                'assignee': None,
                'tasks': [],
                'follow_ups': follow_ups,
                'today': today,
                'gym': {'name': gym_name()},
                'digest_type': 'follow_ups',
            },
            admin_recipients,
        )
        if ok:
            result['admin_emails'] += 1
        else:
            result['errors'] += 1

    return result


def maybe_run_daily_task_reminders(*, force: bool = False) -> dict:
    """
    Run CRM digests at most once per local calendar day when task_reminders is on.

    Claims today's run in DB first (select_for_update) so concurrent app requests
    do not double-send. Used on app startup / authenticated page loads.
    """
    from django.db import transaction

    from crm.models import CRMSettings

    result = {
        'ran': False,
        'skipped': True,
        'reason': '',
        'assignee_emails': 0,
        'admin_emails': 0,
        'errors': 0,
    }

    try:
        with transaction.atomic():
            settings_obj, _ = CRMSettings.objects.select_for_update().get_or_create(pk=1)
            if not settings_obj.task_reminders and not force:
                result['reason'] = 'disabled'
                return result

            today = timezone.localdate()
            last = settings_obj.last_task_reminder_sent
            if (
                not force
                and last
                and timezone.localtime(last).date() >= today
            ):
                result['reason'] = 'already_sent_today'
                return result

            # Claim the day before SMTP so parallel requests skip
            settings_obj.last_task_reminder_sent = timezone.now()
            settings_obj.save(update_fields=['last_task_reminder_sent', 'updated_at'])
    except Exception:
        logger.exception('CRM daily reminder claim failed')
        result['reason'] = 'claim_failed'
        result['errors'] = 1
        return result

    try:
        # Temporarily ensure digest runs even if toggle was force-overridden
        digest = send_task_reminder_digest()
        if digest.get('skipped') and not force:
            result['reason'] = 'disabled'
            return result
        result.update(
            {
                'ran': True,
                'skipped': False,
                'reason': 'sent',
                'assignee_emails': digest.get('assignee_emails', 0),
                'admin_emails': digest.get('admin_emails', 0),
                'errors': digest.get('errors', 0),
            }
        )
        return result
    except Exception:
        logger.exception('CRM daily reminder send failed')
        result['ran'] = True
        result['skipped'] = False
        result['reason'] = 'send_failed'
        result['errors'] = 1
        return result
