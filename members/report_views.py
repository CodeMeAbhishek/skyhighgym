"""Phase 4 operational reports: sales, balance due, expired, attendance range."""

from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import render
from django.views.decorators.http import require_GET

from members.enhanced_permissions import has_model_permission
from members.models import PaymentHistory
from members.utils.report_export import export_tabular
from members.utils.report_queries import (
    attendance_range_records,
    attendance_range_summary,
    balance_due_rows,
    default_attendance_range,
    default_sales_range,
    expired_member_row,
    expired_members_qs,
    parse_report_date,
    sales_payments_qs,
    sales_summary,
)


def _can_view_payment_reports(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'PaymentHistory', 'view')
        or has_model_permission(user, 'Member', 'view')
    )


def _can_export_payment_reports(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'PaymentHistory', 'export')
        or has_model_permission(user, 'Member', 'export')
        or has_model_permission(user, 'PaymentHistory', 'view')
    )


def _can_view_attendance_reports(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'AttendanceRecord', 'view')
        or has_model_permission(user, 'Member', 'view')
    )


def _can_export_attendance_reports(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'AttendanceRecord', 'export')
        or has_model_permission(user, 'Member', 'export')
        or has_model_permission(user, 'AttendanceRecord', 'view')
    )


def _export_format(request) -> str:
    return (request.GET.get('format') or '').strip().lower()


@login_required
@require_GET
def sales_report(request):
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view sales reports.')

    default_from, default_to = default_sales_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    payment_method = (request.GET.get('method') or '').strip()
    payment_type = (request.GET.get('type') or '').strip()
    search = (request.GET.get('search') or '').strip()

    qs = sales_payments_qs(
        date_from=date_from,
        date_to=date_to,
        payment_method=payment_method,
        payment_type=payment_type,
        search=search,
    )
    summary = sales_summary(qs)

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        if not _can_export_payment_reports(request.user):
            raise PermissionDenied('You do not have permission to export sales reports.')
        headers = [
            'Date',
            'Invoice',
            'Reg No',
            'Member',
            'Phone',
            'Type',
            'Method',
            'Amount',
            'CGST',
            'SGST',
            'Remaining',
            'Transaction ID',
        ]
        rows = []
        for p in qs:
            rows.append(
                [
                    p.payment_date,
                    p.invoice_number or '',
                    p.member.reg_no if p.member_id else '',
                    p.member.name if p.member_id else '',
                    p.member.phone if p.member_id else '',
                    p.payment_type,
                    p.payment_method or '',
                    p.amount,
                    p.cgst_amount,
                    p.sgst_amount,
                    p.rem_amount,
                    p.transaction_id or '',
                ]
            )
        return export_tabular(
            request=request,
            filename_base=f'sales_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=rows,
            fmt=fmt,
            date_cols={1},
            sheet_title='Sales',
        )

    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'members/reports/sales.html',
        {
            'page_obj': page_obj,
            'summary': summary,
            'date_from': date_from,
            'date_to': date_to,
            'payment_method': payment_method,
            'payment_type': payment_type,
            'search': search,
            'method_choices': PaymentHistory._meta.get_field('payment_method').choices,
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def balance_due_report(request):
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view balance due reports.')

    search = (request.GET.get('search') or '').strip()
    rows, grand_total = balance_due_rows(search=search)

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        if not _can_export_payment_reports(request.user):
            raise PermissionDenied('You do not have permission to export balance due reports.')
        headers = [
            'Reg No',
            'Member',
            'Phone',
            'Total Due',
            'Payment Date',
            'Payment Amount',
            'Remaining',
            'Method',
            'Invoice',
        ]
        export_rows = []
        for bucket in rows:
            member = bucket['member']
            for pay in bucket['payments']:
                export_rows.append(
                    [
                        member.reg_no,
                        member.name,
                        member.phone or '',
                        bucket['total_due'],
                        pay.payment_date,
                        pay.amount,
                        pay.rem_amount,
                        pay.payment_method or '',
                        pay.invoice_number or '',
                    ]
                )
        return export_tabular(
            request=request,
            filename_base='balance_due',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            date_cols={5},
            sheet_title='Balance Due',
        )

    paginator = Paginator(rows, 40)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'members/reports/balance_due.html',
        {
            'page_obj': page_obj,
            'grand_total': grand_total,
            'member_count': len(rows),
            'search': search,
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def expired_members_report(request):
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view expired member reports.')

    search = (request.GET.get('search') or '').strip()
    members = expired_members_qs(search=search)

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        if not _can_export_payment_reports(request.user):
            raise PermissionDenied('You do not have permission to export expired member reports.')
        headers = [
            'Reg No',
            'Member',
            'Phone',
            'Ended On',
            'Days Ago',
            'Program',
            'Plan',
            'Package',
            'Suggested Renewal',
        ]
        export_rows = []
        for member in members:
            row = expired_member_row(member)
            export_rows.append(
                [
                    row['member'].reg_no,
                    row['member'].name,
                    row['member'].phone or '',
                    row['ended_on'],
                    row['days_ago'],
                    row['program_type'],
                    row['plan'],
                    row['package_name'],
                    row['renewal_value'],
                ]
            )
        return export_tabular(
            request=request,
            filename_base='expired_members',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            date_cols={4},
            sheet_title='Expired Members',
        )

    paginator = Paginator(members, 50)
    page_obj = paginator.get_page(request.GET.get('page'))
    display_rows = [expired_member_row(m) for m in page_obj.object_list]

    return render(
        request,
        'members/reports/expired.html',
        {
            'page_obj': page_obj,
            'display_rows': display_rows,
            'search': search,
            'total_count': paginator.count,
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def attendance_report(request):
    if not _can_view_attendance_reports(request.user):
        raise PermissionDenied('You do not have permission to view attendance reports.')

    default_from, default_to = default_attendance_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    status = (request.GET.get('status') or '').strip().lower()
    search = (request.GET.get('search') or '').strip()

    qs = attendance_range_records(
        date_from=date_from,
        date_to=date_to,
        status=status,
        search=search,
    )
    summary = attendance_range_summary(qs)

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        if not _can_export_attendance_reports(request.user):
            raise PermissionDenied('You do not have permission to export attendance reports.')
        headers = ['Date', 'Reg No', 'Member', 'Phone', 'Status', 'Notes']
        rows = [
            [
                r.date,
                r.member.reg_no if r.member_id else '',
                r.member.name if r.member_id else '',
                r.member.phone if r.member_id else '',
                r.status,
                r.notes or '',
            ]
            for r in qs
        ]
        return export_tabular(
            request=request,
            filename_base=f'attendance_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=rows,
            fmt=fmt,
            date_cols={1},
            sheet_title='Attendance',
        )

    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'members/reports/attendance.html',
        {
            'page_obj': page_obj,
            'summary': summary,
            'date_from': date_from,
            'date_to': date_to,
            'status': status,
            'search': search,
            'can_export': _can_export_attendance_reports(request.user),
        },
    )
