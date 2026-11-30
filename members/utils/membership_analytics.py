"""Package-tier membership analytics (GymOWl Membership Analytics capability)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Count, Sum
from django.db.models.functions import Coalesce

from members.models import MemberMembership, MembershipPackage, PaymentHistory


def previous_period(date_from: date, date_to: date) -> tuple[date, date]:
    """Same-length window ending the day before date_from."""
    span = (date_to - date_from).days
    prev_to = date_from - timedelta(days=1)
    prev_from = prev_to - timedelta(days=span)
    return prev_from, prev_to


def _memberships_in_range(date_from: date, date_to: date, category: str = ''):
    qs = MemberMembership.objects.filter(
        package_id__isnull=False,
        start_date__gte=date_from,
        start_date__lte=date_to,
    )
    cat = (category or '').strip()
    if cat:
        qs = qs.filter(package__category=cat)
    return qs


def package_analytics_rows(
    *,
    date_from: date,
    date_to: date,
    category: str = '',
) -> list[dict[str, Any]]:
    """
    One row per package with sales in the window.
    When a category filter is set, also list active packages in that category with zeros.
    """
    sold = (
        _memberships_in_range(date_from, date_to, category)
        .values(
            'package_id',
            'package__name',
            'package__category',
            'package__duration_value',
            'package__duration_unit',
            'package__session_limit',
            'package__base_rate',
        )
        .annotate(memberships_sold=Count('id'))
        .order_by('-memberships_sold', 'package__name')
    )

    period_ids_by_pkg: dict[int, list[int]] = {}
    for mm in _memberships_in_range(date_from, date_to, category).values('id', 'package_id'):
        period_ids_by_pkg.setdefault(mm['package_id'], []).append(mm['id'])

    all_period_ids = [pid for ids in period_ids_by_pkg.values() for pid in ids]
    paid_by_period: dict[int, Decimal] = {}
    billed_by_period: dict[int, Decimal] = {}
    if all_period_ids:
        for row in (
            PaymentHistory.objects.filter(
                refers_to__isnull=True,
                period_id__in=all_period_ids,
            )
            .values('period_id')
            .annotate(
                paid=Coalesce(Sum('amount'), Decimal('0')),
                billed=Coalesce(Sum('amount'), Decimal('0')) + Coalesce(Sum('rem_amount'), Decimal('0')),
            )
        ):
            paid_by_period[row['period_id']] = row['paid'] or Decimal('0')
            billed_by_period[row['period_id']] = row['billed'] or Decimal('0')

    paid_by_pkg: dict[int, Decimal] = {}
    billed_by_pkg: dict[int, Decimal] = {}
    for pkg_id, period_ids in period_ids_by_pkg.items():
        paid_by_pkg[pkg_id] = sum(
            (paid_by_period.get(pid, Decimal('0')) for pid in period_ids),
            Decimal('0'),
        )
        billed_by_pkg[pkg_id] = sum(
            (billed_by_period.get(pid, Decimal('0')) for pid in period_ids),
            Decimal('0'),
        )

    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    max_sold = 0
    for row in sold:
        pkg_id = row['package_id']
        seen.add(pkg_id)
        sold_count = int(row['memberships_sold'] or 0)
        max_sold = max(max_sold, sold_count)
        paid = paid_by_pkg.get(pkg_id, Decimal('0'))
        invoice = billed_by_pkg.get(pkg_id, Decimal('0'))
        sessions = row['package__session_limit']
        unit = (row['package__duration_unit'] or 'MONTHS').lower()
        duration = f"{row['package__duration_value']} {unit}"
        rows.append({
            'package_id': pkg_id,
            'name': row['package__name'],
            'category': row['package__category'],
            'duration': duration,
            'invoice_amount': invoice,
            'sessions': sessions,
            'sessions_label': str(sessions) if sessions is not None else 'Unlimited',
            'paid_amount': paid,
            'memberships_sold': sold_count,
        })

    if category:
        for pkg in MembershipPackage.objects.filter(is_active=True, category=category).exclude(pk__in=seen):
            rows.append({
                'package_id': pkg.pk,
                'name': pkg.name,
                'category': pkg.category,
                'duration': pkg.get_duration_display_label(),
                'invoice_amount': Decimal('0'),
                'sessions': pkg.session_limit,
                'sessions_label': str(pkg.session_limit) if pkg.session_limit is not None else 'Unlimited',
                'paid_amount': Decimal('0'),
                'memberships_sold': 0,
            })

    for r in rows:
        sold_n = int(r['memberships_sold'])
        r['bar_pct'] = int(round((sold_n / max_sold) * 100)) if max_sold and sold_n else 0

    return rows


def period_totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    sold = sum(int(r['memberships_sold']) for r in rows)
    invoice = sum((r['invoice_amount'] or Decimal('0')) for r in rows)
    paid = sum((r['paid_amount'] or Decimal('0')) for r in rows)
    collection_pct = float((paid / invoice) * 100) if invoice else None
    return {
        'memberships_sold': sold,
        'invoice_amount': invoice,
        'paid_amount': paid,
        'collection_pct': round(collection_pct, 1) if collection_pct is not None else None,
    }


def delta_pct(current: int | float | Decimal, previous: int | float | Decimal) -> float | None:
    """Percent change previous → current. None when previous is zero."""
    try:
        prev = float(previous or 0)
        cur = float(current or 0)
    except (TypeError, ValueError):
        return None
    if prev == 0:
        return None if cur == 0 else 100.0
    return round(((cur - prev) / abs(prev)) * 100, 1)


def enrich_period_compare(current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    """Attach sold/invoice/paid deltas for standout KPI strip."""
    return {
        **current,
        'sold_delta': delta_pct(current.get('memberships_sold'), previous.get('memberships_sold')),
        'invoice_delta': delta_pct(current.get('invoice_amount'), previous.get('invoice_amount')),
        'paid_delta': delta_pct(current.get('paid_amount'), previous.get('paid_amount')),
    }


def category_card_counts(date_from: date, date_to: date) -> list[dict[str, Any]]:
    """Sold membership counts per package category for KPI cards."""
    counts = {
        row['package__category']: int(row['c'] or 0)
        for row in (
            _memberships_in_range(date_from, date_to, '')
            .values('package__category')
            .annotate(c=Count('id'))
        )
        if row['package__category']
    }
    total = sum(counts.values()) or 0
    icons = {
        MembershipPackage.CATEGORY_GENERAL: 'fa-dumbbell',
        MembershipPackage.CATEGORY_PT: 'fa-user-friends',
        MembershipPackage.CATEGORY_COMPLETE: 'fa-medal',
        MembershipPackage.CATEGORY_GROUP: 'fa-users',
    }
    cards = []
    for value, label in MembershipPackage.CATEGORY_CHOICES:
        count = counts.get(value, 0)
        share = int(round((count / total) * 100)) if total else 0
        cards.append({
            'value': value,
            'label': label,
            'count': count,
            'share_pct': share,
            'icon': icons.get(value, 'fa-tag'),
        })
    return cards


def top_package(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    ranked = [r for r in rows if int(r.get('memberships_sold') or 0) > 0]
    if not ranked:
        return None
    return max(ranked, key=lambda r: int(r['memberships_sold']))
