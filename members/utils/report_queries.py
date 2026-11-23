"""Query builders for Phase 4 operational reports."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Optional

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone

from members.membership_utils import get_member_list_annotations
from members.models import AttendanceRecord, Member, PaymentHistory


def parse_report_date(raw: Optional[str], default: Optional[date] = None) -> date:
    if not raw:
        return default or timezone.now().date()
    try:
        return date.fromisoformat(str(raw).strip())
    except (TypeError, ValueError):
        return default or timezone.now().date()


def default_sales_range() -> tuple[date, date]:
    today = timezone.now().date()
    start = today.replace(day=1)
    return start, today


def sales_payments_qs(
    *,
    date_from: date,
    date_to: date,
    payment_method: str = '',
    payment_type: str = '',
    search: str = '',
):
    qs = (
        PaymentHistory.objects.filter(
            refers_to__isnull=True,
            payment_date__gte=date_from,
            payment_date__lte=date_to,
        )
        .select_related('member', 'period', 'period__package')
        .order_by('-payment_date', '-pk')
    )
    method = (payment_method or '').strip().upper()
    if method:
        qs = qs.filter(payment_method=method)
    ptype = (payment_type or '').strip().upper()
    if ptype in {'GYM', 'PP'}:
        qs = qs.filter(payment_type=ptype)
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
    aggregates = qs.aggregate(
        total_amount=Coalesce(Sum('amount'), Decimal('0')),
        total_cgst=Coalesce(Sum('cgst_amount'), Decimal('0')),
        total_sgst=Coalesce(Sum('sgst_amount'), Decimal('0')),
        payment_count=Count('id'),
    )
    by_method = list(
        qs.values('payment_method')
        .annotate(
            total=Coalesce(Sum('amount'), Decimal('0')),
            count=Count('id'),
        )
        .order_by('payment_method')
    )
    for row in by_method:
        row['label'] = row['payment_method'] or 'Unknown'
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


def balance_due_rows(*, search: str = '') -> tuple[list[dict[str, Any]], Decimal]:
    """Members with rem_amount > 0 on non-refund payments."""
    dues_qs = (
        PaymentHistory.objects.filter(refers_to__isnull=True, rem_amount__gt=0)
        .select_related('member', 'period')
        .order_by('member__name', '-payment_date')
    )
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


def expired_members_qs(*, search: str = ''):
    """Members with past membership and no current/future (non-transferred) period."""
    qs = (
        Member.objects.all()
        .annotate(**get_member_list_annotations())
        .filter(has_past_any=True, has_current_or_future_any=False)
        .order_by('-latest_past_end_any', 'name')
    )
    term = (search or '').strip()
    if term:
        qs = qs.filter(
            Q(name__icontains=term)
            | Q(reg_no__icontains=term)
            | Q(phone__icontains=term)
        )
    return qs.prefetch_related('memberships', 'memberships__package')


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
