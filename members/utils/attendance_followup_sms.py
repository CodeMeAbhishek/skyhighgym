"""Attendance follow-up SMS: one automatic send per absence episode, plus manual resend."""

from __future__ import annotations

from typing import Any

from django.db.models import Q
from django.utils import timezone

from members.utils.member_sms import KIND_FOLLOWUP, send_member_sms


def followup_episode_key(last_present) -> str:
    if last_present is None:
        return 'never'
    return last_present.isoformat()


def followup_auto_ref(episode: str) -> str:
    return f'fu:a:{episode}'


def followup_manual_ref(episode: str) -> str:
    stamp = timezone.now().strftime('%Y%m%d%H%M%S%f')
    return f'fu:m:{episode}:{stamp}'[:64]


def followup_sms_context(member, row: dict) -> dict[str, Any]:
    never = row.get('last_present') is None
    days = row.get('days_inactive')
    return {
        'NAME': (getattr(member, 'name', None) or '').strip() or 'Member',
        'NEVER': never,
        'DAYS': '' if days is None else str(days),
    }


def latest_followup_sms(member, episode: str):
    from members.models import MemberSmsLog

    auto_ref = followup_auto_ref(episode)
    manual_prefix = f'fu:m:{episode}:'
    return (
        MemberSmsLog.objects.filter(member_id=member.pk, kind=KIND_FOLLOWUP)
        .filter(Q(ref_key=auto_ref) | Q(ref_key__startswith=manual_prefix))
        .order_by('-sent_at')
        .first()
    )


def episode_auto_closed(member, episode: str) -> bool:
    """True when this episode already got an automatic send or a terminal Allow SMS skip."""
    from members.models import MemberNotifyLog, MemberSmsLog

    auto_ref = followup_auto_ref(episode)
    if MemberSmsLog.objects.filter(
        member_id=member.pk, kind=KIND_FOLLOWUP, ref_key=auto_ref
    ).exists():
        return True
    return MemberNotifyLog.objects.filter(
        member_id=member.pk,
        channel=MemberNotifyLog.CHANNEL_SMS,
        kind=KIND_FOLLOWUP,
        ref_key=auto_ref,
        status=MemberNotifyLog.STATUS_SKIPPED,
        detail='sms_gate_off',
    ).exists()


def _record_gate_skip(member, ref_key: str) -> None:
    from members.models import MemberNotifyLog

    MemberNotifyLog.objects.create(
        member=member,
        channel=MemberNotifyLog.CHANNEL_SMS,
        kind=KIND_FOLLOWUP,
        ref_key=ref_key,
        status=MemberNotifyLog.STATUS_SKIPPED,
        recipient=(getattr(member, 'phone', None) or '')[:254],
        detail='sms_gate_off',
    )


def current_followup_row(member_id: int) -> dict | None:
    from members.attendance_views import attendance_followup_rows

    data = attendance_followup_rows()
    for row in data['followup_rows']:
        if row['member'].pk == member_id:
            return row
    return None


def send_manual_followup_sms(member, row: dict):
    episode = followup_episode_key(row.get('last_present'))
    return send_member_sms(
        member,
        KIND_FOLLOWUP,
        context=followup_sms_context(member, row),
        ref_key=followup_manual_ref(episode),
    )


def run_followup_sms() -> dict[str, int]:
    """Send one automatic SMS for each member who has reached the Config follow-up days."""
    from members.attendance_views import attendance_followup_rows

    result = {'sent': 0, 'skipped': 0, 'failed': 0}
    data = attendance_followup_rows()
    for row in data['followup_rows']:
        member = row['member']
        episode = followup_episode_key(row.get('last_present'))
        auto_ref = followup_auto_ref(episode)
        if episode_auto_closed(member, episode):
            result['skipped'] += 1
            continue
        sent = send_member_sms(
            member,
            KIND_FOLLOWUP,
            context=followup_sms_context(member, row),
            ref_key=auto_ref,
        )
        if sent.ok:
            result['sent'] += 1
        elif sent.skipped:
            result['skipped'] += 1
            if sent.reason == 'sms_gate_off':
                _record_gate_skip(member, auto_ref)
        else:
            result['failed'] += 1
    return result
