"""Unified Follow Up rows: CRM LeadFollowUp + member renewal / birthday / expired / balance due."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Min, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from crm.models import LeadFollowUp
from members.models import Member, MemberMembership, PaymentHistory

# GymOWl Follow Type labels (filter UI parity)
GYMOWL_FOLLOW_TYPES = [
    ('balance_due', 'Balance Due'),
    ('enquiry', 'Enquiry'),
    ('feedback', 'Feedback'),
    ('membership_renewal', 'Membership Renewal'),
    ('trial', 'Trial'),
    ('birthday', 'Birthday'),
    ('anniversary', 'Anniversary'),
    ('expired_membership', 'Expired Membership'),
    ('absent_member', 'Absent Member'),
]

GYMOWL_STATUS = [
    ('PENDING', 'PENDING'),
    ('DONE', 'DONE'),
    ('MISSED', 'MISSED'),
]


def _aware_end_of_day(d: date):
    return timezone.make_aware(datetime.combine(d, datetime.strptime('23:59', '%H:%M').time()))


def _norm_type(value: str) -> str:
    return (value or '').strip().lower().replace(' ', '_').replace('-', '_')


def _matches_follow_type(follow_type_l: str, *, kind: str, type_label: str) -> bool:
    if not follow_type_l or follow_type_l in ('all', 'all_types', ''):
        return True
    key = _norm_type(follow_type_l)
    label_l = (type_label or '').strip().lower()
    kind_l = (kind or '').strip().lower()

    mapping = {
        'balance_due': ('balance_due',),
        'enquiry': ('crm',),
        'feedback': (),
        'membership_renewal': ('renewal',),
        'renewal': ('renewal',),
        'trial': (),
        'birthday': ('birthday',),
        'anniversary': (),
        'expired_membership': ('expired',),
        'expired': ('expired',),
        'absent_member': (),
        'crm': ('crm',),
        'crm_follow_up': ('crm',),
    }
    if key in mapping:
        allowed = mapping[key]
        if not allowed:
            return False
        return kind_l in allowed
    # Free-text / CRM CALL/VISIT etc.
    if key in label_l.replace(' ', '_') or key in label_l:
        return True
    return False


def _row_when_date(when) -> date | None:
    if when is None:
        return None
    return when.date() if hasattr(when, 'date') else when


# Staff call order: hottest first, then soonest due, then work type, then name
_HEAT_RANK = {'HOT': 0, 'WARM': 1, 'COLD': 2}
_KIND_RANK = {
    'balance_due': 0,  # money owed — collect first
    'expired': 1,      # already lapsed
    'birthday': 2,     # same-day goodwill
    'renewal': 3,      # ending soon
    'crm': 4,          # enquiry / scheduled CRM
}


def _business_sort_key(row: dict[str, Any]):
    heat = (row.get('convertibility') or row.get('score') or '').upper()
    due = row.get('due_on') or _row_when_date(row.get('when')) or date.max
    return (
        _HEAT_RANK.get(heat, 9),
        due,
        _KIND_RANK.get(row.get('kind') or '', 9),
        (row.get('name') or '').casefold(),
    )


def build_followup_rows(
    *,
    user,
    today: date | None = None,
    mine: bool = False,
    follow_type: str = '',
    convertibility: str = '',
    status: str = '',
    assigned_to: str = '',
    allocate_to_me: bool = False,
    search: str = '',
    date_on: date | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    dismissed_renewal: set | None = None,
    dismissed_birthday: set | None = None,
    dismissed_expired: set | None = None,
    dismissed_balance_due: set | None = None,
    include_crm: bool = True,
    include_renewal: bool = True,
    include_birthday: bool = True,
    include_expired: bool = True,
    include_balance_due: bool = True,
) -> list[dict[str, Any]]:
    today = today or timezone.localdate()
    now = timezone.now()
    dismissed_renewal = dismissed_renewal or set()
    dismissed_birthday = dismissed_birthday or set()
    dismissed_expired = dismissed_expired or set()
    dismissed_balance_due = dismissed_balance_due or set()
    rows: list[dict[str, Any]] = []
    follow_type_l = _norm_type(follow_type)
    convertibility_u = (convertibility or '').strip().upper()
    status_u = (status or '').strip().upper()
    search_l = (search or '').strip().lower()
    # Single-day shortcut used by CRM Follow Up page
    if date_on is not None and date_from is None and date_to is None:
        date_from = date_to = date_on
    if date_from is not None and date_to is not None and date_from > date_to:
        date_from, date_to = date_to, date_from
    date_scoped = date_from is not None and date_to is not None
    # Default queue = open work (PENDING + MISSED), matching GymOWl default PENDING-heavy list
    want_done = status_u == 'DONE'
    want_missed_only = status_u == 'MISSED'
    want_pending_only = status_u == 'PENDING'
    want_open = status_u in ('', 'PENDING', 'MISSED')

    def _passes_common(row: dict[str, Any]) -> bool:
        if convertibility_u and convertibility_u not in ('ALL', ''):
            if (row.get('convertibility') or '').upper() != convertibility_u:
                return False
        if search_l:
            blob = f"{row.get('name') or ''} {row.get('phone') or ''}".lower()
            if search_l not in blob:
                return False
        if date_scoped:
            d = _row_when_date(row.get('when'))
            if d is None or d < date_from or d > date_to:
                return False
        if not _matches_follow_type(
            follow_type_l,
            kind=row.get('kind') or '',
            type_label=row.get('follow_up_type') or '',
        ):
            return False
        st = (row.get('status_label') or 'PENDING').upper()
        if want_done and st != 'DONE':
            return False
        if want_pending_only and st != 'PENDING':
            return False
        if want_missed_only and st != 'MISSED':
            return False
        return True

    def _status_for_when(when, completed: bool) -> str:
        if completed:
            return 'DONE'
        if when is None:
            return 'PENDING'
        if when < now:
            return 'MISSED'
        return 'PENDING'

    if include_crm:
        if want_done:
            qs = (
                LeadFollowUp.objects.filter(completed=True)
                .select_related(
                    'lead', 'lead__status', 'lead__source', 'lead__assigned_to',
                    'created_by', 'allocate_to',
                )
                .order_by('-completed_at', '-scheduled_date')
            )
        elif want_open:
            qs = (
                LeadFollowUp.objects.filter(completed=False)
                .select_related(
                    'lead', 'lead__status', 'lead__source', 'lead__assigned_to',
                    'created_by', 'allocate_to',
                )
                .order_by('scheduled_date')
            )
        else:
            qs = LeadFollowUp.objects.none()

        if mine:
            qs = qs.filter(
                Q(lead__assigned_to=user)
                | Q(created_by=user)
                | Q(allocate_to=user)
            )
        if allocate_to_me:
            qs = qs.filter(allocate_to=user)
        if assigned_to.isdigit():
            qs = qs.filter(
                Q(lead__assigned_to_id=int(assigned_to)) | Q(allocate_to_id=int(assigned_to))
            )
        if convertibility_u and convertibility_u != 'ALL':
            qs = qs.filter(convertibility=convertibility_u)

        for fu in qs[:500]:
            # GymOWl "Enquiry" follow type ≈ CRM scheduled follow-ups
            type_label = 'Enquiry'
            if fu.follow_up_type and fu.follow_up_type not in ('CALL', 'OTHER', ''):
                type_label = fu.get_follow_up_type_display()
            st = _status_for_when(fu.scheduled_date, fu.completed)
            due_on = _row_when_date(fu.scheduled_date)
            row = {
                'kind': 'crm',
                'pk': fu.pk,
                'name': fu.lead.full_name,
                'phone': fu.lead.phone or '',
                'follow_up_type': type_label,
                'follow_up_type_key': fu.follow_up_type or 'OTHER',
                'when': fu.scheduled_date,
                'due_on': due_on,
                'status_label': st,
                'convertibility': fu.convertibility or 'UNKNOWN',
                'convertibility_display': fu.get_convertibility_display() if fu.convertibility else '—',
                'score': fu.lead.score_tier,
                'comment': fu.notes or '',
                'allocate': (
                    fu.allocate_to.get_full_name() or fu.allocate_to.username
                    if fu.allocate_to_id else (
                        fu.lead.assigned_to.get_full_name() or fu.lead.assigned_to.username
                        if fu.lead.assigned_to_id else '—'
                    )
                ),
                'scheduled_by': (
                    fu.created_by.get_full_name() or fu.created_by.username
                    if fu.created_by_id else '—'
                ),
                'lead_id': fu.lead_id,
                'lead_pk': fu.lead.pk,
                'member_id': fu.lead.converted_to_member_id,
                'source': fu.lead.source.name if fu.lead.source_id else '—',
                'lead_status': fu.lead.status.name if fu.lead.status_id else '—',
                'lead_status_color': getattr(fu.lead.status, 'color', '#6c757d') if fu.lead.status_id else '#6c757d',
                'obj': fu,
            }
            if _passes_common(row):
                rows.append(row)

    # Synthetic rows only for open statuses (GymOWl shows them as PENDING)
    if want_open and not want_done:
        if include_renewal and _matches_follow_type(follow_type_l, kind='renewal', type_label='Membership Renewal'):
            if not allocate_to_me and not (assigned_to and assigned_to.isdigit()):
                # GymOWl dashboard: renewal FUs are stamped on the selected day when that
                # day is "today" (upcoming ends in ~30d). Historical days only keep CRM /
                # birthday / expired rows that actually fell on that date.
                include_renewals_now = (not date_scoped) or (date_from <= today <= date_to)
                if include_renewals_now:
                    window_start = today
                    window_end = today + timedelta(days=30)
                    # GymOWl shows these on the selected/current day, not on end_date
                    stamp_day = today if (not date_scoped or date_from <= today <= date_to) else window_start
                    for m in (
                        Member.objects.filter(
                            memberships__end_date__gte=window_start,
                            memberships__end_date__lte=window_end,
                            memberships__status=MemberMembership.STATUS_ACTIVE,
                        )
                        .annotate(
                            renew_end=Min(
                                'memberships__end_date',
                                filter=Q(memberships__end_date__gte=window_start)
                                & Q(memberships__end_date__lte=window_end),
                            )
                        )
                        .distinct()
                        .order_by('renew_end', 'name')[:200]
                    ):
                        if m.pk in dismissed_renewal:
                            continue
                        days = (m.renew_end - today).days if m.renew_end else 99
                        score = 'HOT' if days <= 7 else ('WARM' if days <= 14 else 'COLD')
                        if date_scoped:
                            when = _aware_end_of_day(stamp_day)
                        else:
                            when = (
                                _aware_end_of_day(m.renew_end or today)
                                if m.renew_end
                                else timezone.now()
                            )
                        plan = ''
                        mm = (
                            m.memberships.filter(end_date=m.renew_end)
                            .order_by('-start_date')
                            .first()
                        )
                        if mm:
                            plan = f'{mm.plan}, renewal due on {mm.end_date.strftime("%d-%m-%Y")}'
                        row = {
                            'kind': 'renewal',
                            'pk': f'renew-{m.pk}',
                            'name': m.name,
                            'phone': m.phone or '',
                            'follow_up_type': 'Membership Renewal',
                            'follow_up_type_key': 'RENEWAL',
                            'when': when,
                            'due_on': m.renew_end or today,
                            'status_label': _status_for_when(when, False),
                            'convertibility': score,
                            'convertibility_display': {
                                'HOT': 'Hot',
                                'WARM': 'Warm',
                                'COLD': 'Cold',
                            }[score],
                            'score': score,
                            'comment': plan,
                            'allocate': '—',
                            'scheduled_by': 'System',
                            'lead_id': None,
                            'lead_pk': None,
                            'member_id': m.pk,
                            'source': '—',
                            'lead_status': '—',
                            'lead_status_color': '#6c757d',
                            'obj': None,
                        }
                        if _passes_common(row):
                            rows.append(row)

        if include_birthday and _matches_follow_type(follow_type_l, kind='birthday', type_label='Birthday'):
            if not allocate_to_me and not (assigned_to and assigned_to.isdigit()):
                bday_days: list[date]
                if date_scoped:
                    # Cap multi-day ranges so birthday scan stays bounded
                    span = (date_to - date_from).days
                    if span > 62:
                        bday_days = [date_from + timedelta(days=i) for i in range(63)]
                    else:
                        bday_days = [
                            date_from + timedelta(days=i) for i in range(span + 1)
                        ]
                else:
                    bday_days = [today]
                bday_q = Q()
                for d in bday_days:
                    bday_q |= Q(dob__month=d.month, dob__day=d.day)
                for m in (
                    Member.objects.filter(dob__isnull=False)
                    .filter(bday_q)
                    .order_by('-pk')[:200]
                ):
                    if m.pk in dismissed_birthday:
                        continue
                    # Stamp on the matching day inside the selected range
                    stamp = today
                    if m.dob:
                        for d in bday_days:
                            if m.dob.month == d.month and m.dob.day == d.day:
                                stamp = d
                                break
                    when = _aware_end_of_day(stamp)
                    row = {
                        'kind': 'birthday',
                        'pk': f'bday-{m.pk}',
                        'name': m.name,
                        'phone': m.phone or '',
                        'follow_up_type': 'Birthday',
                        'follow_up_type_key': 'BIRTHDAY',
                        'when': when,
                        'due_on': stamp,
                        'status_label': _status_for_when(when, False),
                        'convertibility': 'HOT',
                        'convertibility_display': 'Hot',
                        'score': 'HOT',
                        'comment': 'Birthday Wish',
                        'allocate': '—',
                        'scheduled_by': 'System',
                        'lead_id': None,
                        'lead_pk': None,
                        'member_id': m.pk,
                        'source': '—',
                        'lead_status': '—',
                        'lead_status_color': '#6c757d',
                        'obj': None,
                    }
                    if _passes_common(row):
                        rows.append(row)

        if include_expired and _matches_follow_type(follow_type_l, kind='expired', type_label='Expired Membership'):
            if not allocate_to_me and not (assigned_to and assigned_to.isdigit()):
                if date_scoped:
                    # GymOWl: only memberships whose follow-up date falls in the filter
                    exp_start, exp_end = date_from, date_to
                else:
                    exp_start = today - timedelta(days=30)
                    exp_end = today - timedelta(days=1)
                active_ids = set(
                    MemberMembership.objects.filter(
                        status=MemberMembership.STATUS_ACTIVE,
                        end_date__gte=today,
                    ).values_list('member_id', flat=True)
                )
                expired_qs = (
                    MemberMembership.objects.filter(
                        end_date__gte=exp_start,
                        end_date__lte=exp_end,
                        end_date__lt=today,
                    )
                    .exclude(member_id__in=active_ids)
                    .select_related('member')
                    .order_by('end_date', 'member__name')
                )
                seen = set()
                for mm in expired_qs[:300]:
                    m = mm.member
                    if m.pk in seen or m.pk in dismissed_expired:
                        continue
                    seen.add(m.pk)
                    end = mm.end_date
                    when = _aware_end_of_day(end or today)
                    row = {
                        'kind': 'expired',
                        'pk': f'exp-{m.pk}',
                        'name': m.name,
                        'phone': m.phone or '',
                        'follow_up_type': 'Expired Membership',
                        'follow_up_type_key': 'EXPIRED',
                        'when': when,
                        'due_on': end or today,
                        'status_label': _status_for_when(when, False),
                        'convertibility': 'HOT',
                        'convertibility_display': 'Hot',
                        'score': 'HOT',
                        'comment': (
                            f'Today membership will be expired for {m.name}, {m.phone}'
                            if end == today
                            else f'Membership ended on {end.strftime("%d-%m-%Y")}' if end else 'Membership expired'
                        ),
                        'allocate': '—',
                        'scheduled_by': 'System',
                        'lead_id': None,
                        'lead_pk': None,
                        'member_id': m.pk,
                        'source': '—',
                        'lead_status': '—',
                        'lead_status_color': '#6c757d',
                        'obj': None,
                    }
                    if _passes_common(row):
                        rows.append(row)

        if include_balance_due and _matches_follow_type(
            follow_type_l, kind='balance_due', type_label='Balance Due'
        ):
            if not allocate_to_me and not (assigned_to and assigned_to.isdigit()):
                # Unpaid rem on sale payments. Stamp on rem_amount_due_date when set;
                # otherwise show on "today" so Dashboard always surfaces open dues.
                dues = (
                    PaymentHistory.objects.filter(
                        refers_to__isnull=True,
                        rem_amount__gt=0,
                    )
                    .values('member_id')
                    .annotate(
                        total_due=Coalesce(Sum('rem_amount'), Decimal('0')),
                        earliest_due=Min('rem_amount_due_date'),
                    )
                    .order_by('earliest_due', 'member_id')
                )
                member_ids = [d['member_id'] for d in dues if d['member_id']]
                members_by_id = {
                    m.pk: m
                    for m in Member.objects.filter(pk__in=member_ids).only('id', 'name', 'phone')
                }
                for d in dues[:300]:
                    mid = d['member_id']
                    if not mid or mid in dismissed_balance_due:
                        continue
                    m = members_by_id.get(mid)
                    if not m:
                        continue
                    total_due = d['total_due'] or Decimal('0')
                    if total_due <= 0:
                        continue
                    due_day = d['earliest_due'] or today
                    # Date-scoped queues: due-date in range, or undated dues when today is in range.
                    if date_scoped:
                        if d['earliest_due'] is not None:
                            if due_day < date_from or due_day > date_to:
                                continue
                        elif not (date_from <= today <= date_to):
                            continue
                        if d['earliest_due'] is None:
                            due_day = today
                    when = _aware_end_of_day(due_day)
                    amt = f'{total_due:.0f}' if total_due == total_due.to_integral_value() else f'{total_due}'
                    if d['earliest_due']:
                        comment = (
                            f'Outstanding ₹{amt} — collect by {d["earliest_due"].strftime("%d-%m-%Y")}'
                        )
                    else:
                        comment = f'Outstanding ₹{amt} — no due date set'
                    row = {
                        'kind': 'balance_due',
                        'pk': f'due-{m.pk}',
                        'name': m.name,
                        'phone': m.phone or '',
                        'follow_up_type': 'Balance Due',
                        'follow_up_type_key': 'BALANCE_DUE',
                        'when': when,
                        'due_on': due_day,
                        'status_label': _status_for_when(when, False),
                        'convertibility': 'HOT',
                        'convertibility_display': 'Hot',
                        'score': 'HOT',
                        'comment': comment,
                        'amount_due': total_due,
                        'allocate': '—',
                        'scheduled_by': 'System',
                        'lead_id': None,
                        'lead_pk': None,
                        'member_id': m.pk,
                        'source': '—',
                        'lead_status': '—',
                        'lead_status_color': '#6c757d',
                        'obj': None,
                    }
                    if _passes_common(row):
                        rows.append(row)

    # Business order: Hot → Warm → Cold, soonest due first, then work type, then name
    rows.sort(key=_business_sort_key)
    return rows


def split_by_due(rows: list[dict[str, Any]], now=None):
    """Legacy helper for dashboard / callers that still want due buckets."""
    now = now or timezone.now()
    today = timezone.localdate()
    overdue, due_today, upcoming = [], [], []
    for r in rows:
        when = r.get('when')
        if when is None:
            upcoming.append(r)
            continue
        d = when.date() if hasattr(when, 'date') else when
        if d < today:
            overdue.append(r)
        elif d == today:
            if hasattr(when, 'hour') and when < now:
                overdue.append(r)
            else:
                due_today.append(r)
        else:
            upcoming.append(r)
    return overdue, due_today, upcoming[:50]
