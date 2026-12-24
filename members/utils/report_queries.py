"""Query builders for Phase 4 operational reports."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Optional

from django.db.models import Count, Exists, OuterRef, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from members.membership_utils import get_member_list_annotations
from members.models import AttendanceRecord, Member, MemberMembership, PaymentHistory

PAYMENT_HUB_KPI_CHOICES = ('revenue', 'pending', 'renewal', 'due_paid')
BALANCE_PAYMENT_NOTE_PREFIX = 'Balance payment'


def parse_report_date(raw: Optional[str], default: Optional[date] = None) -> date:
    if not raw:
        return default or timezone.now().date()
    try:
        return date.fromisoformat(str(raw).strip())
    except (TypeError, ValueError):
        return default or timezone.now().date()


def parse_optional_report_date(raw: Optional[str]) -> Optional[date]:
    """Parse YYYY-MM-DD; empty/invalid → None (no filter on that bound)."""
    if raw is None or not str(raw).strip():
        return None
    try:
        return date.fromisoformat(str(raw).strip())
    except (TypeError, ValueError):
        return None


def default_sales_range() -> tuple[date, date]:
    today = timezone.now().date()
    start = today.replace(day=1)
    return start, today


def normalize_date_bounds(
    date_from: Optional[date],
    date_to: Optional[date],
) -> tuple[Optional[date], Optional[date]]:
    if date_from and date_to and date_from > date_to:
        return date_to, date_from
    return date_from, date_to


def sales_payments_qs(
    *,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    invoice_from: Optional[date] = None,
    invoice_to: Optional[date] = None,
    due_from: Optional[date] = None,
    due_to: Optional[date] = None,
    payment_method: str = '',
    payment_type: str = '',
    created_by: str | int | None = None,
    category: str = '',
    trainer_id: str | int | None = None,
    tax: str = '',
    search: str = '',
):
    """
    Payment hub / sales list queryset.

    Date axes (GymOWl /payment/list dual filters + SHG payment_date):
    - payment_date: date_from / date_to
    - invoice: invoice_from / invoice_to on Coalesce(invoice_date, payment_date)
    - due: due_from / due_to on rem_amount_due_date (GymOWl Due Date)
    - created_by: staff user id who recorded the payment (GymOWl Closed By)
    - category: package category (GymOWl Membership Type)
    - trainer_id: period trainer / assigned_trainer
    - tax: unused (GST removed from product; kept for call-site compat)
    """
    date_from, date_to = normalize_date_bounds(date_from, date_to)
    invoice_from, invoice_to = normalize_date_bounds(invoice_from, invoice_to)
    due_from, due_to = normalize_date_bounds(due_from, due_to)

    qs = (
        PaymentHistory.objects.filter(refers_to__isnull=True)
        .select_related(
            'member',
            'period',
            'period__package',
            'period__trainer',
            'period__assigned_trainer',
            'created_by',
        )
        .order_by('-payment_date', '-pk')
    )
    if date_from is not None:
        qs = qs.filter(payment_date__gte=date_from)
    if date_to is not None:
        qs = qs.filter(payment_date__lte=date_to)

    if invoice_from is not None or invoice_to is not None:
        # GymOWl Invoice Date; fall back to payment_date when invoice_date is unset.
        qs = qs.annotate(
            _eff_invoice_date=Coalesce('invoice_date', 'payment_date'),
        )
        if invoice_from is not None:
            qs = qs.filter(_eff_invoice_date__gte=invoice_from)
        if invoice_to is not None:
            qs = qs.filter(_eff_invoice_date__lte=invoice_to)

    if due_from is not None:
        qs = qs.filter(rem_amount_due_date__gte=due_from)
    if due_to is not None:
        qs = qs.filter(rem_amount_due_date__lte=due_to)

    method = (payment_method or '').strip().upper()
    if method:
        from members.models import PaymentModeSplit
        split_pks = PaymentModeSplit.objects.filter(
            payment_method=method
        ).values_list('payment_id', flat=True)
        qs = qs.filter(
            Q(payment_method=method) | Q(pk__in=split_pks)
        ).distinct()
    ptype = (payment_type or '').strip().upper()
    valid_types = {c[0] for c in PaymentHistory.PAYMENT_TYPE_CHOICES}
    if ptype in valid_types:
        qs = qs.filter(payment_type=ptype)
    created_by_raw = str(created_by or '').strip()
    if created_by_raw.isdigit():
        qs = qs.filter(created_by_id=int(created_by_raw))
    cat = (category or '').strip().upper()
    if cat:
        qs = qs.filter(period__package__category=cat)
    trainer_raw = str(trainer_id or '').strip()
    if trainer_raw.isdigit():
        tid = int(trainer_raw)
        qs = qs.filter(Q(period__assigned_trainer_id=tid) | Q(period__trainer_id=tid))
    term = (search or '').strip()
    if term:
        qs = qs.filter(
            Q(member__name__icontains=term)
            | Q(member__reg_no__icontains=term)
            | Q(member__phone__icontains=term)
            | Q(invoice_number__icontains=term)
            | Q(transaction_id__icontains=term)
        )
    return qs


def sales_summary(qs) -> dict[str, Any]:
    from collections import defaultdict
    from members.models import PaymentModeSplit

    aggregates = qs.aggregate(
        total_amount=Coalesce(Sum('amount'), Decimal('0')),
        payment_count=Count('id'),
    )
    aggregates['total_cgst'] = Decimal('0')
    aggregates['total_sgst'] = Decimal('0')

    # Split-aware by_method: use split rows for payments that have splits,
    # payment_method+amount for single-mode payments.
    split_payment_pks = set(
        PaymentModeSplit.objects.filter(payment__in=qs)
        .values_list('payment_id', flat=True)
        .distinct()
    )
    method_totals: dict = defaultdict(lambda: {'total': Decimal('0'), 'count': 0})
    for row in (
        qs.exclude(pk__in=split_payment_pks)
        .values('payment_method')
        .annotate(total=Coalesce(Sum('amount'), Decimal('0')), count=Count('id'))
    ):
        m = row['payment_method'] or 'Unknown'
        method_totals[m]['total'] += row['total']
        method_totals[m]['count'] += row['count']
    for row in (
        PaymentModeSplit.objects.filter(payment__in=qs)
        .values('payment_method')
        .annotate(
            total=Coalesce(Sum('amount'), Decimal('0')),
            count=Count('payment_id', distinct=True),
        )
    ):
        m = row['payment_method'] or 'Unknown'
        method_totals[m]['total'] += row['total']
        method_totals[m]['count'] += row['count']
    by_method = [
        {'payment_method': m, 'label': m, 'total': v['total'], 'count': v['count']}
        for m, v in sorted(method_totals.items())
    ]

    by_type = list(
        qs.values('payment_type')
        .annotate(
            total=Coalesce(Sum('amount'), Decimal('0')),
            count=Count('id'),
        )
        .order_by('payment_type')
    )
    return {
        **aggregates,
        'by_method': by_method,
        'by_type': by_type,
    }


def _as_money(value) -> Decimal:
    return (value or Decimal('0')).quantize(Decimal('0.01'))


def _sum_amount(qs) -> Decimal:
    return _as_money(qs.aggregate(total=Coalesce(Sum('amount'), Decimal('0')))['total'])


def _renewal_payments_qs(qs):
    """Renewal = linked period with a prior membership for the same member (dashboard rule)."""
    prior_membership_qs = MemberMembership.objects.filter(
        member=OuterRef('member_id'),
        start_date__lt=OuterRef('period__start_date'),
    ).exclude(pk=OuterRef('period_id'))
    return (
        qs.exclude(payment_type__in=['FREEZE', 'UPGRADE', 'RESALE', 'TRANSFER'])
        .annotate(has_prior=Exists(prior_membership_qs))
        .filter(period__isnull=False, has_prior=True)
    )


def normalize_payment_hub_kpi(raw: Optional[str]) -> str:
    value = (raw or 'revenue').strip().lower()
    if value in {'all', 'total', 'total_revenue'}:
        return 'revenue'
    if value in {'balance', 'pending_payment', 'total_pending'}:
        return 'pending'
    if value in {'paiddue', 'due', 'due_paid_payments'}:
        return 'due_paid'
    if value not in PAYMENT_HUB_KPI_CHOICES:
        return 'revenue'
    return value


def apply_payment_hub_kpi(qs, kpi: str):
    """Narrow list rows for a selected hub KPI; amounts stay on full base qs."""
    key = normalize_payment_hub_kpi(kpi)
    if key == 'pending':
        return qs.filter(rem_amount__gt=0), key
    if key == 'renewal':
        return _renewal_payments_qs(qs), key
    if key == 'due_paid':
        return qs.filter(
            Q(clears_payment__isnull=False)
            | Q(notes__istartswith=BALANCE_PAYMENT_NOTE_PREFIX)
        ), key
    return qs, key


def payment_hub_kpis(base_qs) -> dict[str, Any]:
    """
    GymOWl /payment/list-comparable summary cards for the current filter range.

    Computed on the date/method/type base queryset (not on the active kpi slice).
    """
    revenue_amount = _sum_amount(base_qs)
    revenue_count = base_qs.count()

    pending_qs = base_qs.filter(rem_amount__gt=0)
    pending_agg = pending_qs.aggregate(
        total=Coalesce(Sum('rem_amount'), Decimal('0')),
        count=Count('id'),
    )

    renewal_qs = _renewal_payments_qs(base_qs)
    renewal_amount = _sum_amount(renewal_qs)
    renewal_count = renewal_qs.count()

    due_paid_qs = base_qs.filter(
        Q(clears_payment__isnull=False)
        | Q(notes__istartswith=BALANCE_PAYMENT_NOTE_PREFIX)
    )
    due_paid_amount = _sum_amount(due_paid_qs)
    due_paid_count = due_paid_qs.count()

    return {
        'revenue_amount': revenue_amount,
        'revenue_count': revenue_count,
        'pending_amount': _as_money(pending_agg['total']),
        'pending_count': pending_agg['count'] or 0,
        'renewal_amount': renewal_amount,
        'renewal_count': renewal_count,
        'due_paid_amount': due_paid_amount,
        'due_paid_count': due_paid_count,
    }


def balance_due_rows(
    *,
    search: str = '',
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
) -> tuple[list[dict[str, Any]], Decimal]:
    """Members with rem_amount > 0 on non-refund payments.

    Optional date_from/date_to limit which due payments are included (GymOWl
    Balance Due date window on the payment date).
    """
    date_from, date_to = normalize_date_bounds(date_from, date_to)
    dues_qs = (
        PaymentHistory.objects.filter(refers_to__isnull=True, rem_amount__gt=0)
        .select_related('member', 'period')
        .order_by('member__name', '-payment_date')
    )
    if date_from is not None:
        dues_qs = dues_qs.filter(payment_date__gte=date_from)
    if date_to is not None:
        dues_qs = dues_qs.filter(payment_date__lte=date_to)
    term = (search or '').strip()
    if term:
        dues_qs = dues_qs.filter(
            Q(member__name__icontains=term)
            | Q(member__reg_no__icontains=term)
            | Q(member__phone__icontains=term)
        )

    by_member: dict[int, dict[str, Any]] = {}
    for pay in dues_qs:
        bucket = by_member.get(pay.member_id)
        if bucket is None:
            bucket = {
                'member': pay.member,
                'total_due': Decimal('0'),
                'payments': [],
            }
            by_member[pay.member_id] = bucket
        due = pay.rem_amount or Decimal('0')
        bucket['total_due'] += due
        bucket['payments'].append(pay)

    rows = sorted(by_member.values(), key=lambda r: (-r['total_due'], r['member'].name or ''))
    grand_total = sum((r['total_due'] for r in rows), Decimal('0'))
    return rows, grand_total


def expired_members_qs(
    *,
    search: str = '',
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    category: str = '',
    trainer_id: str | int | None = None,
):
    """Members with past membership and no current/future (non-transferred) period."""
    date_from, date_to = normalize_date_bounds(date_from, date_to)
    qs = (
        Member.objects.all()
        .annotate(**get_member_list_annotations())
        .filter(has_past_any=True, has_current_or_future_any=False)
        .order_by('-latest_past_end_any', 'name')
    )
    if date_from is not None:
        qs = qs.filter(latest_past_end_any__gte=date_from)
    if date_to is not None:
        qs = qs.filter(latest_past_end_any__lte=date_to)
    cat = (category or '').strip().upper()
    if cat:
        qs = qs.filter(memberships__package__category=cat).distinct()
    trainer_raw = str(trainer_id or '').strip()
    if trainer_raw.isdigit():
        tid = int(trainer_raw)
        qs = qs.filter(
            Q(memberships__assigned_trainer_id=tid) | Q(memberships__trainer_id=tid)
        ).distinct()
    term = (search or '').strip()
    if term:
        qs = qs.filter(
            Q(name__icontains=term)
            | Q(reg_no__icontains=term)
            | Q(phone__icontains=term)
        )
    return qs.prefetch_related(
        'memberships',
        'memberships__package',
        'memberships__trainer',
        'memberships__assigned_trainer',
    )


def expired_member_row(member) -> dict[str, Any]:
    today = timezone.now().date()
    memberships = list(member.memberships.all())
    candidates = [
        m
        for m in memberships
        if m.end_date and (m.end_date < today or m.transferred_to_id)
    ]
    last = max(candidates, key=lambda m: (m.end_date or date.min, m.pk)) if candidates else None
    if last is None and memberships:
        last = max(memberships, key=lambda m: (m.end_date or date.min, m.pk))

    package = getattr(last, 'package', None) if last else None
    renewal_value = None
    if package is not None:
        renewal_value = package.rack_rate or package.base_rate

    days_ago = None
    if last and last.end_date and last.end_date < today:
        days_ago = (today - last.end_date).days

    return {
        'member': member,
        'last_membership': last,
        'ended_on': last.end_date if last else None,
        'days_ago': days_ago,
        'plan': (last.plan if last else '') or '',
        'program_type': (last.program_type if last else '') or '',
        'package_name': package.name if package else '',
        'renewal_value': renewal_value,
    }


def attendance_range_records(
    *,
    date_from: date,
    date_to: date,
    status: str = '',
    search: str = '',
):
    qs = (
        AttendanceRecord.objects.filter(date__gte=date_from, date__lte=date_to)
        .select_related('member', 'marked_by')
        .order_by('-date', 'member__name')
    )
    st = (status or '').strip().lower()
    if st in {AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_ABSENT}:
        qs = qs.filter(status=st)
    term = (search or '').strip()
    if term:
        qs = qs.filter(
            Q(member__name__icontains=term)
            | Q(member__reg_no__icontains=term)
            | Q(member__phone__icontains=term)
        )
    return qs


def attendance_range_summary(qs) -> dict[str, Any]:
    aggregates = qs.aggregate(
        total=Count('id'),
        present=Count('id', filter=Q(status=AttendanceRecord.STATUS_PRESENT)),
        absent=Count('id', filter=Q(status=AttendanceRecord.STATUS_ABSENT)),
        members=Count('member_id', distinct=True),
    )
    return aggregates


def default_attendance_range() -> tuple[date, date]:
    today = timezone.now().date()
    return today - timedelta(days=6), today


def default_due_membership_range() -> tuple[date, date]:
    """GymOWl-style short end-date window (today → +7 days)."""
    today = timezone.now().date()
    return today, today + timedelta(days=7)


def param_truthy(raw: Optional[str]) -> bool:
    return (raw or '').strip().lower() in {'1', 'true', 'yes', 'on'}


def due_membership_qs(
    *,
    date_from: date,
    date_to: date,
    without_resale: bool = False,
    exclude_upcoming: bool = False,
    search: str = '',
    category: str = '',
    trainer_id: str | int | None = None,
):
    """
    Membership periods whose end_date falls in [date_from, date_to].

    - without_resale: exclude members who already have a RESALE payment
    - exclude_upcoming: exclude periods that have not started yet (start_date > today)
    - category: package category (GymOWl Membership Type)
    - trainer_id: assigned_trainer or trainer
    """
    date_from, date_to = normalize_date_bounds(date_from, date_to)
    today = timezone.now().date()

    qs = (
        MemberMembership.objects.filter(
            end_date__gte=date_from,
            end_date__lte=date_to,
            transferred_to__isnull=True,
        )
        .exclude(status=MemberMembership.STATUS_TRANSFERRED)
        .select_related(
            'member',
            'package',
            'trainer',
            'assigned_trainer',
        )
        .prefetch_related('payments')
        .order_by('end_date', 'member__name', 'pk')
    )

    if exclude_upcoming:
        qs = qs.filter(Q(start_date__isnull=True) | Q(start_date__lte=today))

    if without_resale:
        resale_members = PaymentHistory.objects.filter(
            payment_type='RESALE',
            member_id=OuterRef('member_id'),
        )
        qs = qs.annotate(_has_resale=Exists(resale_members)).filter(_has_resale=False)

    cat = (category or '').strip().upper()
    if cat:
        qs = qs.filter(package__category=cat)

    trainer_raw = str(trainer_id or '').strip()
    if trainer_raw.isdigit():
        tid = int(trainer_raw)
        qs = qs.filter(Q(assigned_trainer_id=tid) | Q(trainer_id=tid))

    term = (search or '').strip()
    if term:
        qs = qs.filter(
            Q(member__name__icontains=term)
            | Q(member__reg_no__icontains=term)
            | Q(member__phone__icontains=term)
        )
    return qs


def due_membership_row(membership: MemberMembership, *, today: Optional[date] = None) -> dict[str, Any]:
    today = today or timezone.now().date()
    member = membership.member
    package = membership.package
    trainer = membership.assigned_trainer or membership.trainer

    # Same filter as latest_sale_payment_for_period — skip refunds, dues
    # receipts, freeze, and transfer fee rows.
    _non_sale = {'FREEZE', 'TRANSFER'}
    sale_payments = [
        p
        for p in membership.payments.all()
        if (
            p.refers_to_id is None
            and getattr(p, 'clears_payment_id', None) is None
            and (p.payment_type or '').upper() not in _non_sale
        )
    ]
    sale_payments.sort(key=lambda p: (p.pk or 0,), reverse=True)
    primary = sale_payments[0] if sale_payments else None

    price = None
    discount = None
    if primary is not None:
        price = primary.amount
        discount = primary.discount_amount
    if price is None and package is not None:
        price = package.rack_rate or package.base_rate

    if membership.start_date and membership.start_date > today:
        status_label = 'Upcoming'
    else:
        status_label = membership.get_status_display() if membership.status else 'Active'

    plan_label = ''
    if package and package.name:
        plan_label = package.name
    elif membership.plan:
        plan_label = membership.plan
    if membership.program_type:
        plan_label = f'{plan_label} ({membership.program_type})'.strip() if plan_label else membership.program_type

    return {
        'membership': membership,
        'member': member,
        'plan': plan_label or '—',
        'start_date': membership.start_date,
        'end_date': membership.end_date,
        'trainer_name': trainer.name if trainer else '',
        'price': price,
        'discount': discount,
        'status': status_label,
    }


def due_membership_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    expected = sum((r['price'] or Decimal('0') for r in rows), Decimal('0'))
    return {
        'member_count': len({r['member'].pk for r in rows}),
        'row_count': len(rows),
        'expected_business': expected,
    }


# --- SMS / WhatsApp send log, PT sales, referrals (screen 39) ---


def message_send_log_rows(
    *,
    date_from: date,
    date_to: date,
    search: str = '',
    kind: str = '',
) -> list[dict[str, Any]]:
    """
    Desk message log: successful TextBee member SMS (MemberSmsLog) plus
    WhatsApp expiry/birthday sends.

    Status is app-side accepted/sent (TextBee batch id / WA message id), not
    carrier handset delivery receipts.
    """
    from datetime import datetime, time

    from django.utils import timezone as dj_tz

    from members.models import MemberSmsLog, WhatsAppBirthdayLog, WhatsAppReminderLog

    start_dt = dj_tz.make_aware(datetime.combine(date_from, time.min))
    end_dt = dj_tz.make_aware(datetime.combine(date_to, time.max))
    search = (search or '').strip()
    kind = (kind or '').strip().lower()

    sms_kind_values = {value for value, _label in MemberSmsLog.KIND_CHOICES}
    rows: list[dict[str, Any]] = []

    include_sms = kind in {'', 'sms'} or kind in sms_kind_values
    include_wa_reminder = kind in {'', 'whatsapp', 'reminder', 'expiry'}
    include_wa_birthday = kind in {'', 'whatsapp', 'birthday'}

    if include_sms:
        sms_qs = (
            MemberSmsLog.objects.filter(sent_at__gte=start_dt, sent_at__lte=end_dt)
            .exclude(member__is_hidden=True)
            .select_related('member')
            .order_by('-sent_at')
        )
        if kind in sms_kind_values:
            sms_qs = sms_qs.filter(kind=kind)
        if search:
            sms_qs = sms_qs.filter(
                Q(member__name__icontains=search)
                | Q(member__reg_no__icontains=search)
                | Q(member__phone__icontains=search)
                | Q(phone__icontains=search)
                | Q(batch_id__icontains=search)
                | Q(ref_key__icontains=search)
                | Q(message__icontains=search)
            )
        from members.utils.member_sms import message_body_for_sms_log

        sms_labels = dict(MemberSmsLog.KIND_CHOICES)
        for log in sms_qs:
            # Older rows predate MemberSmsLog.message — reconstruct + backfill.
            body = message_body_for_sms_log(log, persist=True)
            rows.append(
                {
                    'sent_at': log.sent_at,
                    'delivered_at': log.sent_at,
                    'channel': 'SMS',
                    'kind': sms_labels.get(log.kind, log.kind),
                    'detail': (log.ref_key or '').strip(),
                    'member': log.member,
                    'phone': (log.phone or (log.member.phone if log.member_id else '') or ''),
                    'message': body,
                    'message_id': log.batch_id or '',
                    # MemberSmsLog only stores TextBee-accepted sends (GymOWl "Delivered").
                    'status': 'Delivered',
                    'sr_no': log.pk,
                }
            )

    if include_wa_reminder:
        rem_qs = (
            WhatsAppReminderLog.objects.filter(sent_at__gte=start_dt, sent_at__lte=end_dt)
            .exclude(member__is_hidden=True)
            .select_related('member', 'membership')
            .order_by('-sent_at')
        )
        if search:
            rem_qs = rem_qs.filter(
                Q(member__name__icontains=search)
                | Q(member__reg_no__icontains=search)
                | Q(member__phone__icontains=search)
                | Q(message_id__icontains=search)
            )
        stage_labels = dict(WhatsAppReminderLog.STAGE_CHOICES)
        for log in rem_qs:
            rows.append(
                {
                    'sent_at': log.sent_at,
                    'delivered_at': log.sent_at,
                    'channel': 'WhatsApp',
                    'kind': 'Expiry reminder',
                    'detail': stage_labels.get(log.stage, log.stage),
                    'member': log.member,
                    'phone': (log.member.phone if log.member_id else '') or '',
                    'message': '',
                    'message_id': log.message_id or '',
                    'status': 'Sent',
                    'sr_no': log.pk,
                }
            )

    if include_wa_birthday:
        bday_qs = (
            WhatsAppBirthdayLog.objects.filter(sent_at__gte=start_dt, sent_at__lte=end_dt)
            .exclude(member__is_hidden=True)
            .select_related('member')
            .order_by('-sent_at')
        )
        if search:
            bday_qs = bday_qs.filter(
                Q(member__name__icontains=search)
                | Q(member__reg_no__icontains=search)
                | Q(member__phone__icontains=search)
                | Q(message_id__icontains=search)
            )
        for log in bday_qs:
            rows.append(
                {
                    'sent_at': log.sent_at,
                    'delivered_at': log.sent_at,
                    'channel': 'WhatsApp',
                    'kind': 'Birthday',
                    'detail': f'Year {log.year}',
                    'member': log.member,
                    'phone': (log.member.phone if log.member_id else '') or '',
                    'message': '',
                    'message_id': log.message_id or '',
                    'status': 'Sent',
                    'sr_no': log.pk,
                }
            )

    rows.sort(key=lambda r: r['sent_at'] or start_dt, reverse=True)
    return rows


EMAIL_REPORT_KIND_LABELS = {
    'new': 'New membership payment',
    'renew': 'Renew / resale payment',
    'upgrade': 'Upgrade payment',
    'balance': 'Balance / collect dues',
    'thank_you': 'Thank you for visiting',
    'due': 'Membership due reminder',
    'birthday': 'Birthday wish',
    'followup': 'Attendance follow-up reminder',
    'invoice': 'Invoice email',
    'plan': 'Fitness plan email',
    'bulk': 'Bulk member email',
    'bounce': 'Bounce / failed delivery',
    'digest': 'Owner expiry digest',
}

EMAIL_REPORT_STATUS_LABELS = {
    'sent': 'Sent',
    'skipped': 'Skipped',
    'failed': 'Failed',
    'queued': 'Queued',
}


def email_send_log_rows(
    *,
    date_from: date,
    date_to: date,
    search: str = '',
    kind: str = '',
    status: str = '',
) -> list[dict[str, Any]]:
    """
    Desk email log: member and owner email attempts from MemberNotifyLog.

    Includes sent, skipped, and failed rows. Hidden members are omitted.
    Sale-job queue rows are omitted.
    """
    from datetime import datetime, time

    from django.utils import timezone as dj_tz

    from members.models import MemberNotifyLog

    start_dt = dj_tz.make_aware(datetime.combine(date_from, time.min))
    end_dt = dj_tz.make_aware(datetime.combine(date_to, time.max))
    search = (search or '').strip()
    kind = (kind or '').strip().lower()
    status = (status or '').strip().lower()

    qs = (
        MemberNotifyLog.objects.filter(
            created_at__gte=start_dt,
            created_at__lte=end_dt,
            channel__in=(
                MemberNotifyLog.CHANNEL_EMAIL,
                MemberNotifyLog.CHANNEL_OWNER_EMAIL,
            ),
        )
        .exclude(kind=MemberNotifyLog.KIND_SALE_JOB)
        .exclude(member__is_hidden=True)
        .select_related('member')
        .order_by('-created_at', '-id')
    )
    if kind == 'owner':
        qs = qs.filter(channel=MemberNotifyLog.CHANNEL_OWNER_EMAIL)
    elif kind == 'member':
        qs = qs.filter(channel=MemberNotifyLog.CHANNEL_EMAIL)
    elif kind:
        qs = qs.filter(kind=kind)
    if status in EMAIL_REPORT_STATUS_LABELS:
        qs = qs.filter(status=status)
    if search:
        qs = qs.filter(
            Q(member__name__icontains=search)
            | Q(member__reg_no__icontains=search)
            | Q(recipient__icontains=search)
            | Q(subject__icontains=search)
            | Q(detail__icontains=search)
            | Q(kind__icontains=search)
        )

    rows: list[dict[str, Any]] = []
    for log in qs:
        kind_label = EMAIL_REPORT_KIND_LABELS.get(log.kind, log.kind)
        if log.channel == MemberNotifyLog.CHANNEL_OWNER_EMAIL:
            kind_label = f'Owner — {kind_label}'
        subject = (log.subject or '').strip() or kind_label
        rows.append(
            {
                'sent_at': log.created_at,
                'channel': (
                    'Owner email'
                    if log.channel == MemberNotifyLog.CHANNEL_OWNER_EMAIL
                    else 'Email'
                ),
                'kind': kind_label,
                'kind_key': log.kind,
                'detail': (log.detail or '').strip(),
                'member': log.member,
                'email': (log.recipient or (log.member.email if log.member_id else '') or ''),
                'subject': subject,
                'status': EMAIL_REPORT_STATUS_LABELS.get(log.status, log.status),
                'status_key': log.status,
                'sr_no': log.pk,
            }
        )
    return rows


def pt_sales_qs(
    *,
    date_from: date,
    date_to: date,
    trainer_id: str = '',
    search: str = '',
):
    """Personal Programme periods with start_date in range (PT sales proxy)."""
    qs = (
        MemberMembership.objects.filter(
            program_type='PP',
            start_date__gte=date_from,
            start_date__lte=date_to,
        )
        .select_related('member', 'package', 'trainer', 'assigned_trainer')
        .prefetch_related('payments')
        .order_by('-start_date', '-pk')
    )
    if trainer_id:
        try:
            tid = int(str(trainer_id).strip())
        except (TypeError, ValueError):
            tid = None
        if tid:
            qs = qs.filter(Q(trainer_id=tid) | Q(assigned_trainer_id=tid))
    search = (search or '').strip()
    if search:
        qs = qs.filter(
            Q(member__name__icontains=search)
            | Q(member__reg_no__icontains=search)
            | Q(member__phone__icontains=search)
            | Q(package__name__icontains=search)
            | Q(trainer__name__icontains=search)
            | Q(assigned_trainer__name__icontains=search)
        )
    return qs


def pt_sales_row(membership: MemberMembership) -> dict[str, Any]:
    trainer = membership.trainer or membership.assigned_trainer
    package = membership.package
    amount = Decimal('0')
    invoice = ''
    # Skip refunds, dues receipts, freeze/transfer fees; prefer latest invoice no.
    _non_sale = {'FREEZE', 'TRANSFER'}
    sale_for_invoice = []
    for pay in membership.payments.all():
        if pay.refers_to_id or getattr(pay, 'clears_payment_id', None):
            continue
        ptype = (pay.payment_type or '').upper()
        if ptype in _non_sale:
            continue
        is_pt_sale = ptype in ('PP', 'RESALE', 'UPGRADE') or (
            pay.period_id == membership.pk and membership.program_type == 'PP'
        )
        if not is_pt_sale:
            continue
        amount += pay.amount or Decimal('0')
        sale_for_invoice.append(pay)
    for pay in sorted(sale_for_invoice, key=lambda p: (p.pk or 0), reverse=True):
        if pay.invoice_number:
            invoice = pay.invoice_number
            break
        status = 'Upcoming'
    else:
        status = 'Active'

    return {
        'membership': membership,
        'member': membership.member,
        'trainer_name': trainer.name if trainer else '',
        'package_name': package.name if package else (membership.plan or ''),
        'start_date': membership.start_date,
        'end_date': membership.end_date,
        'total_sessions': sessions,
        'attended_sessions': None,
        'amount': amount,
        'invoice': invoice,
        'status': status,
    }


def pt_sales_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = sum((r['amount'] or Decimal('0') for r in rows), Decimal('0'))
    return {
        'pt_count': len(rows),
        'total_amount': total,
    }


def referral_report_rows(
    *,
    date_from: date,
    date_to: date,
    search: str = '',
    status: str = '',
) -> list[dict[str, Any]]:
    """Referral rewards in range, plus referred members without a reward row."""
    from datetime import datetime, time

    from django.utils import timezone as dj_tz

    from members.models import MemberReferralReward

    start_dt = dj_tz.make_aware(datetime.combine(date_from, time.min))
    end_dt = dj_tz.make_aware(datetime.combine(date_to, time.max))
    search = (search or '').strip()
    status = (status or '').strip()

    reward_qs = (
        MemberReferralReward.objects.filter(applied_at__gte=start_dt, applied_at__lte=end_dt)
        .exclude(referred_member__is_hidden=True)
        .exclude(referrer__is_hidden=True)
        .select_related('referred_member', 'referrer')
        .order_by('-applied_at')
    )
    if status:
        reward_qs = reward_qs.filter(status=status)
    if search:
        reward_qs = reward_qs.filter(
            Q(referred_member__name__icontains=search)
            | Q(referred_member__reg_no__icontains=search)
            | Q(referred_member__phone__icontains=search)
            | Q(referrer__name__icontains=search)
            | Q(referrer__reg_no__icontains=search)
        )

    rows: list[dict[str, Any]] = []
    rewarded_ids: set[int] = set()
    status_labels = dict(MemberReferralReward.STATUS_CHOICES)
    for reward in reward_qs:
        rewarded_ids.add(reward.referred_member_id)
        rows.append(
            {
                'member': reward.referred_member,
                'referrer': reward.referrer,
                'referral_date': reward.applied_at,
                'referral_type': status_labels.get(reward.status, reward.status),
                'status_code': reward.status,
                'email': (reward.referred_member.email if reward.referred_member_id else '') or '',
                'source': 'reward',
            }
        )

    # Members linked via referred_by with no reward row yet
    # (Member has no created_at — use earliest membership start as join proxy)
    if not status:
        from django.db.models import Min

        linked_qs = (
            Member.objects.filter(referred_by__isnull=False)
            .exclude(pk__in=rewarded_ids)
            .annotate(joined_on=Min('memberships__start_date'))
            .filter(joined_on__gte=date_from, joined_on__lte=date_to)
            .select_related('referred_by')
            .order_by('-joined_on')
        )
        if search:
            linked_qs = linked_qs.filter(
                Q(name__icontains=search)
                | Q(reg_no__icontains=search)
                | Q(phone__icontains=search)
                | Q(referred_by__name__icontains=search)
                | Q(referred_by__reg_no__icontains=search)
            )
        for member in linked_qs:
            rows.append(
                {
                    'member': member,
                    'referrer': member.referred_by,
                    'referral_date': member.joined_on,
                    'referral_type': 'Linked (no reward yet)',
                    'status_code': 'linked',
                    'email': member.email or '',
                    'source': 'link',
                }
            )

    def _sort_key(row):
        val = row.get('referral_date') or start_dt
        if isinstance(val, date) and not isinstance(val, datetime):
            return dj_tz.make_aware(datetime.combine(val, time.min))
        return val

    rows.sort(key=_sort_key, reverse=True)
    return rows
