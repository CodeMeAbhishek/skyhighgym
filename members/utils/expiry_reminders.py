"""Shared membership expiry reminder job (SMS, member email, owner digest)."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Callable

from django.utils import timezone

from gym_manager.brand import gym_name
from members.models import MemberMembership, MemberNotifyLog
from members.utils.mail import send_client_mail
from members.utils.member_email import send_member_notify_email
from members.utils.member_notify import _record_notify, run_due_sms
from members.utils.notify_schedule import birthday_sms_sent_today
from members.utils.member_sms import KIND_DUE, context_from_sale
from members.utils.notify_gates import member_email_allowed, owner_email_allowed

logger = logging.getLogger(__name__)

WriteFn = Callable[[str], None]


def _default_writer(msg: str) -> None:
    logger.info('%s', msg)


def run_expiry_reminders_job(*, write: WriteFn | None = None) -> dict[str, Any]:
    """
    Daily due job: due SMS (15/7/1), 7-day member emails, optional owner digest.
    Birthday wishes run on their own cron (notify_schedule). Used by manage.py
    and the web expiry webhook.

    Member due emails and owner digest write ``MemberNotifyLog`` (sent/skipped/failed).
    """
    out: dict[str, Any] = {
        'sms_due': {},
        'sms_birthday': {'sent_today': 0, 'skipped': True, 'reason': 'birthday_runs_on_own_cron'},
        'member_email': {'skipped': False, 'sent': 0, 'failed': 0, 'reason': ''},
        'owner_digest': {'skipped': False, 'sent': False, 'reason': ''},
    }
    w = write or _default_writer

    today = timezone.localdate()
    target_expiry_date = today + timedelta(days=7)
    gate_ref = f'due-email-gate:{today.isoformat()}'
    digest_ref = f'owner-digest:{today.isoformat()}'
    summary_lines: list[str] = []
    summary_lines.append(f"Expiry Reminder Run - {today.strftime('%d-%m-%Y')}")
    summary_lines.append('======================================')

    sms_due = run_due_sms()
    out['sms_due'] = sms_due
    from members.utils.attendance_followup_sms import run_followup_sms

    sms_followup = run_followup_sms()
    out['sms_followup'] = sms_followup
    summary_lines.append(
        f"Follow-up SMS: sent={sms_followup.get('sent', 0)} skipped={sms_followup.get('skipped', 0)} "
        f"failed={sms_followup.get('failed', 0)}"
    )
    w(f'Follow-up SMS: {sms_followup}')
    summary_lines.append(
        f"Due SMS (15/7/1): sent={sms_due.get('sent', 0)} skipped={sms_due.get('skipped', 0)} "
        f"failed={sms_due.get('failed', 0)}"
    )
    w(f'Due SMS: {sms_due}')

    birthday_sent_today = birthday_sms_sent_today()
    out['sms_birthday'] = {
        'sent_today': birthday_sent_today,
        'skipped': True,
        'reason': 'birthday_runs_on_own_cron',
    }
    summary_lines.append(
        f'Birthday SMS: sent earlier today={birthday_sent_today} (own schedule; not re-sent here)'
    )
    w(f'Birthday SMS already sent today: {birthday_sent_today}')

    email_stats = out['member_email']
    if not member_email_allowed('expiry'):
        message = 'Skipped member due emails: notify_gates.'
        w(message)
        summary_lines.append(message)
        email_stats['skipped'] = True
        email_stats['reason'] = 'notify_gates_off'
        _record_notify(
            member=None,
            channel='email',
            kind=KIND_DUE,
            status='skipped',
            ref_key=gate_ref,
            detail='notify_gates_off',
        )
    else:
        memberships = (
            MemberMembership.all_objects.filter(end_date=target_expiry_date)
            .exclude(status=MemberMembership.STATUS_TRANSFERRED)
            .select_related('member', 'package')
        )
        by_member: dict[int, MemberMembership] = {}
        for mship in memberships:
            by_member[mship.member_id] = mship

        if not by_member:
            expiry_label = target_expiry_date.strftime('%d-%m-%Y')
            message = f'No members found expiring on {expiry_label}.'
            w(message)
            summary_lines.append(message)
        else:
            expiry_label = target_expiry_date.strftime('%d-%m-%Y')
            w(f'Found {len(by_member)} members expiring on {expiry_label}.')
            summary_lines.append(
                f'Processing {len(by_member)} members expiring on {expiry_label}.'
            )
            summary_lines.append('--------------------------------------')

            send_count = 0
            fail_count = 0
            successful_sends: list[str] = []
            failed_sends: list[str] = []

            for mship in by_member.values():
                member = mship.member
                hidden = bool(getattr(member, 'is_hidden', False))
                recipient_email = (member.email or '').strip()
                ref = f'due-email:{mship.pk}:{target_expiry_date.isoformat()}'
                if MemberNotifyLog.objects.filter(
                    member=member,
                    channel='email',
                    kind=KIND_DUE,
                    status='sent',
                    ref_key=ref,
                ).exists():
                    if not hidden:
                        w(f'Skipping member {member.name} (ID: {member.pk}) — due email already sent.')
                    continue
                if '@' not in recipient_email:
                    if not hidden:
                        w(f'Skipping member {member.name} (ID: {member.pk}) — no valid email.')
                        fail_count += 1
                    _record_notify(
                        member=member,
                        channel='email',
                        kind=KIND_DUE,
                        status='skipped',
                        ref_key=ref,
                        recipient='',
                        detail='no_valid_email',
                        membership_id=mship.pk,
                    )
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
                        if not hidden:
                            w(
                                f'Successfully sent reminder to {member.name} ({recipient_email})'
                            )
                            successful_sends.append(f'{member.name} ({recipient_email})')
                            send_count += 1
                        _record_notify(
                            member=member,
                            channel='email',
                            kind=KIND_DUE,
                            status='sent',
                            ref_key=ref,
                            recipient=recipient_email,
                            membership_id=mship.pk,
                        )
                    else:
                        if not hidden:
                            fail_count += 1
                            failed_sends.append(
                                f'{member.name} ({recipient_email}): email not sent'
                            )
                        _record_notify(
                            member=member,
                            channel='email',
                            kind=KIND_DUE,
                            status='failed',
                            ref_key=ref,
                            recipient=recipient_email,
                            detail='email_not_sent',
                            membership_id=mship.pk,
                        )
                except Exception as e:
                    logger.exception('Expiry reminder email failed for member %s', member.pk)
                    if not hidden:
                        w(f'Failed to send email to {member.name} ({recipient_email}): {e}')
                        failed_sends.append(f'{member.name} ({recipient_email}): {e}')
                        fail_count += 1
                    _record_notify(
                        member=member,
                        channel='email',
                        kind=KIND_DUE,
                        status='failed',
                        ref_key=ref,
                        recipient=recipient_email,
                        detail=str(e)[:4000],
                        membership_id=mship.pk,
                    )

            email_stats['sent'] = send_count
            email_stats['failed'] = fail_count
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
    w('\n--- Admin Summary ---')
    w(final_summary)
    w('--- End Admin Summary ---')

    digest = out['owner_digest']
    if owner_email_allowed('expiry'):
        digest['sent'] = _send_admin_summary(
            final_summary, write=w, digest_ref=digest_ref
        )
        if not digest['sent']:
            digest['reason'] = 'send_failed_or_no_recipients'
    else:
        digest['skipped'] = True
        digest['reason'] = 'notify_gates_off'
        w('Skipped owner digest: notify_gates owner_email_allowed(expiry) is off.')
        _record_notify(
            member=None,
            channel='owner_email',
            kind=KIND_DUE,
            status='skipped',
            ref_key=digest_ref,
            detail='notify_gates_off',
        )

    out['summary_text'] = final_summary
    return out


def _send_admin_summary(
    summary_text: str,
    *,
    write: WriteFn | None = None,
    digest_ref: str = '',
) -> bool:
    from members.utils.email_helpers import get_admin_emails

    w = write or _default_writer
    ref = digest_ref or f'owner-digest:{timezone.now().date().isoformat()}'
    recipients = get_admin_emails()
    if not recipients:
        w('ADMIN_EMAIL not set in settings. Cannot send summary email.')
        _record_notify(
            member=None,
            channel='owner_email',
            kind=KIND_DUE,
            status='failed',
            ref_key=ref,
            detail='no_admin_recipients',
        )
        return False

    subject = (
        f"{gym_name()} Membership Expiry Reminder Report - "
        f"{timezone.now().date().strftime('%d-%m-%Y')}"
    )
    recipient_join = ', '.join(recipients)[:254]

    try:
        send_client_mail(
            subject=subject,
            message=summary_text,
            recipient_list=recipients,
            fail_silently=False,
        )
        w(f'Successfully sent summary report to {recipients}')
        _record_notify(
            member=None,
            channel='owner_email',
            kind=KIND_DUE,
            status='sent',
            ref_key=ref,
            recipient=recipient_join,
            detail=f'recipients={len(recipients)}',
        )
        return True
    except Exception as e:
        logger.exception('Failed to send owner expiry digest')
        w(f'Failed to send summary email to {recipients}: {e}')
        _record_notify(
            member=None,
            channel='owner_email',
            kind=KIND_DUE,
            status='failed',
            ref_key=ref,
            recipient=recipient_join,
            detail=str(e)[:4000],
        )
        return False
