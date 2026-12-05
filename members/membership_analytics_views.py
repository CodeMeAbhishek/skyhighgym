"""Membership package-tier analytics (GymOWl Membership Analytics parity)."""

from __future__ import annotations

from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render
from django.views.decorators.http import require_GET

from members.enhanced_permissions import has_model_permission
from members.models import MembershipPackage
from members.utils.membership_analytics import (
    category_card_counts,
    enrich_period_compare,
    package_analytics_rows,
    period_totals,
    previous_period,
    top_package,
)
from members.utils.report_export import export_tabular
from members.utils.report_queries import default_sales_range, parse_report_date


def _can_view(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'PaymentHistory', 'view')
        or has_model_permission(user, 'Member', 'view')
        or has_model_permission(user, 'MembershipPackage', 'view')
    )


def _can_export(user) -> bool:
    """Excel/CSV: owners + developers only (OTP still required to stream)."""
    from members.utils.owner_export import is_gym_owner_exporter

    return is_gym_owner_exporter(user)


@login_required
@require_GET
def membership_analytics(request):
    if not _can_view(request.user):
        raise PermissionDenied('You do not have permission to view membership analytics.')

    default_from, default_to = default_sales_range()
    clear = (request.GET.get('clear') or '').strip() == '1'
    if clear:
        date_from, date_to = default_from, default_to
        category = ''
    else:
        date_from = parse_report_date(request.GET.get('from'), default_from)
        date_to = parse_report_date(request.GET.get('to'), default_to)
        category = (request.GET.get('category') or '').strip()
        valid_cats = {c[0] for c in MembershipPackage.CATEGORY_CHOICES}
        if category and category not in valid_cats:
            category = ''

    if date_from > date_to:
        date_from, date_to = date_to, date_from

    try:
        per_page = int(request.GET.get('per_page') or 25)
    except (TypeError, ValueError):
        per_page = 25
    if per_page not in {10, 25, 50, 100}:
        per_page = 25

    rows = package_analytics_rows(
        date_from=date_from,
        date_to=date_to,
        category=category,
    )
    current_raw = period_totals(rows)

    prev_from, prev_to = previous_period(date_from, date_to)
    prev_rows = package_analytics_rows(
        date_from=prev_from,
        date_to=prev_to,
        category=category,
    )
    previous = period_totals(prev_rows)
    current = enrich_period_compare(current_raw, previous)
    leader = top_package(rows)

    fmt = (request.GET.get('format') or '').strip().lower()
    if fmt in {'xlsx', 'csv'}:
        if not _can_export(request.user):
            raise PermissionDenied('You do not have permission to export membership analytics.')
        from members.utils.owner_export import gate_owner_otp_file_export

        gated = gate_owner_otp_file_export(request)
        if gated is not None:
            return gated
        headers = [
            'Package ID',
            'Package Name',
            'Category',
            'Duration',
            'Sessions',
            'Invoice Amount',
            'Paid Amount',
            'Memberships Sold',
        ]
        export_rows = [
            [
                r.get('package_id') or '',
                r['name'],
                r.get('category') or '',
                r['duration'],
                r['sessions_label'],
                r['invoice_amount'],
                r['paid_amount'],
                r['memberships_sold'],
            ]
            for r in rows
        ]
        return export_tabular(
            request=request,
            filename_base=f'membership_analytics_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            sheet_title='Membership Analytics',
        )

    paginator = Paginator(rows, per_page)
    page_obj = paginator.get_page(request.GET.get('page'))
    cards = category_card_counts(date_from, date_to)
    category_label = dict(MembershipPackage.CATEGORY_CHOICES).get(category, '')

    return render(
        request,
        'members/membership_analytics.html',
        {
            'page_obj': page_obj,
            'rows': page_obj.object_list,
            'date_from': date_from,
            'date_to': date_to,
            'prev_from': prev_from,
            'prev_to': prev_to,
            'category': category,
            'category_label': category_label,
            'category_cards': cards,
            'current': current,
            'previous': previous,
            'leader': leader,
            'per_page': per_page,
            'can_export': _can_export(request.user),
            'total_rows': paginator.count,
            'today': date.today(),
            'month_start': date.today().replace(day=1),
            'last_30_from': date.today() - timedelta(days=29),
        },
    )
