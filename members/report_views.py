"""Phase 4 operational reports: sales, balance due, expired, attendance range."""

from __future__ import annotations

import logging
import random
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from members.enhanced_permissions import has_model_permission
from members.models import Employee, MemberReferralReward, MembershipPackage, PaymentHistory
from members.utils.mail import send_system_mail
from members.utils.owner_export import (
    OTP_TTL_MINUTES,
    REPORT_EXPORT_NEXT,
    REPORT_EXPORT_OTP,
    REPORT_EXPORT_OTP_TIME,
    clear_report_export_otp,
    gate_owner_otp_file_export,
    is_gym_owner_exporter,
    mark_report_export_authorized,
    owner_export_otp_recipients,
    require_owner_exporter,
    safe_export_next_url,
)
from members.utils.report_export import export_tabular
from members.utils.report_pagination import paginate_report
from members.utils.report_queries import (
    apply_payment_hub_kpi,
    attendance_range_records,
    attendance_range_summary,
    balance_due_rows,
    default_attendance_range,
    default_due_membership_range,
    default_sales_range,
    due_membership_qs,
    due_membership_row,
    due_membership_summary,
    expired_member_row,
    expired_members_qs,
    email_send_log_rows,
    message_send_log_rows,
    parse_optional_report_date,
    parse_report_date,
    payment_hub_kpis,
    pt_sales_qs,
    pt_sales_row,
    pt_sales_summary,
    referral_report_rows,
    sales_payments_qs,
    sales_summary,
    param_truthy,
)

logger = logging.getLogger(__name__)


def _report_staff_choices():
    from django.contrib.auth import get_user_model

    User = get_user_model()
    return (
        User.objects.filter(recorded_payments__isnull=False)
        .distinct()
        .order_by('first_name', 'last_name', 'username')
    )


def _report_trainer_choices():
    """Active personal/general trainers only — same source as forms/registration."""
    return (
        Employee.objects.filter(is_active=True)
        .filter(Employee.trainer_q())
        .order_by('name')
    )


def _paginate_report(request, object_list):
    return paginate_report(request, object_list)


def _can_view_payment_reports(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'PaymentHistory', 'view')
    )


def _can_export_payment_reports(user) -> bool:
    """Download buttons: gym owners only (OTP still required to stream)."""
    return is_gym_owner_exporter(user)


def _can_view_attendance_reports(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'AttendanceRecord', 'view')
    )


def _can_export_attendance_reports(user) -> bool:
    return is_gym_owner_exporter(user)


def _export_format(request) -> str:
    return (request.GET.get('format') or '').strip().lower()


def _begin_file_export(request):
    """Owner + OTP gate; returns redirect response or None when download may proceed."""
    return gate_owner_otp_file_export(request)


@login_required
@require_http_methods(['GET'])
def report_export_request_otp(request):
    """Send OTP to owner emails, then show verify form."""
    require_owner_exporter(request.user)
    from members.utils.owner_notifications import OTP_BELL_COPY, PURPOSE_REPORT, issue_owner_otp

    try:
        otp = issue_owner_otp(request=request, purpose=PURPOSE_REPORT, actor=request.user)
    except Exception:
        logger.exception('Report export OTP inbox write failed')
        messages.error(request, 'Could not create the OTP. Please try again in a moment.')
        return redirect('members:dashboard')

    request.session[REPORT_EXPORT_OTP] = otp
    request.session[REPORT_EXPORT_OTP_TIME] = timezone.now().isoformat()
    messages.info(request, OTP_BELL_COPY)

    return render(
        request,
        'members/report_export_otp.html',
        {
            'debug_otp': None,
            'next_url': safe_export_next_url(
                request.session.get(REPORT_EXPORT_NEXT),
                reverse('members:dashboard'),
            ),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def report_export_verify_otp(request):
    """Validate OTP then redirect back to the pending report download URL."""
    require_owner_exporter(request.user)
    if request.method != 'POST':
        return redirect('members:report_export_request_otp')

    entered = (request.POST.get('otp') or '').strip()
    session_otp = request.session.get(REPORT_EXPORT_OTP)
    otp_time_str = request.session.get(REPORT_EXPORT_OTP_TIME)
    fallback = reverse('members:dashboard')
    next_url = safe_export_next_url(request.session.get(REPORT_EXPORT_NEXT), fallback)

    if not session_otp or not otp_time_str:
        messages.error(request, 'OTP not found or session expired. Please request a new OTP.')
        return redirect('members:report_export_request_otp')

    try:
        otp_time = timezone.datetime.fromisoformat(otp_time_str)
        if timezone.is_naive(otp_time):
            otp_time = timezone.make_aware(otp_time, timezone.get_current_timezone())
    except ValueError:
        clear_report_export_otp(request)
        messages.error(request, 'Invalid OTP session. Please request a new OTP.')
        return redirect('members:report_export_request_otp')

    from members.utils.owner_notifications import PURPOSE_REPORT, log_otp_outcome

    if timezone.now() - otp_time > timedelta(minutes=OTP_TTL_MINUTES):
        log_otp_outcome(request=request, purpose=PURPOSE_REPORT, outcome='expired')
        clear_report_export_otp(request)
        messages.error(request, 'OTP expired. Please request a new OTP.')
        return redirect('members:report_export_request_otp')

    if entered != session_otp:
        log_otp_outcome(request=request, purpose=PURPOSE_REPORT, outcome='failed')
        messages.error(request, 'Invalid OTP. Please try again.')
        return render(
            request,
            'members/report_export_otp.html',
            {'next_url': next_url, 'debug_otp': None},
        )

    log_otp_outcome(request=request, purpose=PURPOSE_REPORT, outcome='verified')
    mark_report_export_authorized(request)
    request.session.pop(REPORT_EXPORT_NEXT, None)
    messages.success(request, 'OTP verified. Starting download…')
    return redirect(next_url)


@login_required
@require_GET
def payment_list(request):
    """All member payments in one list (GymOwl /payment/list parity)."""
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view payments.')

    default_from, default_to = default_sales_range()
    # Clear: drop date axes back to payment MTD (GymOWl Clear keeps payment_type only).
    if (request.GET.get('clear') or '').strip() in {'1', 'true', 'yes'}:
        date_from, date_to = default_from, default_to
        invoice_from = invoice_to = due_from = due_to = None
        payment_method = ''
        payment_type = ''
        created_by = ''
        kpi_raw = request.GET.get('kpi') or request.GET.get('payment_type_hub') or ''
    else:
        date_from = parse_report_date(request.GET.get('date_from') or request.GET.get('from'), default_from)
        date_to = parse_report_date(request.GET.get('date_to') or request.GET.get('to'), default_to)
        if date_from > date_to:
            date_from, date_to = date_to, date_from

        # GymOWl dual filters: due_start_date/due_end_date + invoice_start_date/invoice_end_date
        invoice_from = parse_optional_report_date(
            request.GET.get('invoice_from') or request.GET.get('invoice_start_date')
        )
        invoice_to = parse_optional_report_date(
            request.GET.get('invoice_to') or request.GET.get('invoice_end_date')
        )
        due_from = parse_optional_report_date(
            request.GET.get('due_from') or request.GET.get('due_start_date')
        )
        due_to = parse_optional_report_date(
            request.GET.get('due_to') or request.GET.get('due_end_date')
        )
        if invoice_from and invoice_to and invoice_from > invoice_to:
            invoice_from, invoice_to = invoice_to, invoice_from
        if due_from and due_to and due_from > due_to:
            due_from, due_to = due_to, due_from

        payment_method = (request.GET.get('payment_method') or request.GET.get('method') or '').strip()
        payment_type = (request.GET.get('payment_type') or request.GET.get('type') or '').strip()
        created_by = (
            request.GET.get('created_by')
            or request.GET.get('staff')
            or ''
        ).strip()
        kpi_raw = request.GET.get('kpi') or request.GET.get('payment_type_hub') or ''

    base_qs = sales_payments_qs(
        date_from=date_from,
        date_to=date_to,
        invoice_from=invoice_from,
        invoice_to=invoice_to,
        due_from=due_from,
        due_to=due_to,
        payment_method=payment_method,
        payment_type=payment_type,
        created_by=created_by,
        search='',
    )
    kpis = payment_hub_kpis(base_qs)
    qs, kpi = apply_payment_hub_kpi(base_qs, kpi_raw)
    summary = sales_summary(qs)
    # Hub cards always reflect the filter range (not the active kpi slice).
    summary = {
        **summary,
        'total_amount': kpis['revenue_amount'],
        'payment_count': kpis['revenue_count'],
        **kpis,
    }

    from django.contrib.auth import get_user_model

    User = get_user_model()
    staff_choices = (
        User.objects.filter(recorded_payments__isnull=False)
        .distinct()
        .order_by('first_name', 'last_name', 'username')
    )

    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get('page'))

    from members.utils.payment_splits import splits_label
    for p in page_obj.object_list:
        p.splits_label_text = splits_label(p)

    return render(
        request,
        'members/payment_list.html',
        {
            'page_obj': page_obj,
            'summary': summary,
            'kpi': kpi,
            'date_from': date_from,
            'date_to': date_to,
            'invoice_from': invoice_from,
            'invoice_to': invoice_to,
            'due_from': due_from,
            'due_to': due_to,
            'payment_method': payment_method,
            'payment_type': payment_type,
            'created_by': created_by,
            'staff_choices': staff_choices,
            'method_choices': PaymentHistory._meta.get_field('payment_method').choices,
            'type_choices': PaymentHistory.PAYMENT_TYPE_CHOICES,
        },
    )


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
    created_by = (
        request.GET.get('created_by') or request.GET.get('staff') or ''
    ).strip()
    category = (request.GET.get('category') or '').strip()
    trainer_id = (request.GET.get('trainer') or '').strip()
    tax = (request.GET.get('tax') or '').strip().lower()
    search = (request.GET.get('search') or '').strip()

    qs = sales_payments_qs(
        date_from=date_from,
        date_to=date_to,
        payment_method=payment_method,
        payment_type=payment_type,
        created_by=created_by,
        category=category,
        trainer_id=trainer_id,
        tax=tax,
        search=search,
    )
    summary = sales_summary(qs)

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
        from members.utils.payment_staff import payment_staff_label

        headers = [
            'Date',
            'Invoice',
            'Reg No',
            'Member',
            'Phone',
            'Type',
            'Method',
            'Package',
            'Amount',
            'Discount',
            'Surcharge',
            'Coupon',
            'CGST',
            'SGST',
            'Remaining',
            'Transaction ID',
            'Created By',
            'Notes',
        ]
        from members.utils.payment_splits import splits_label
        rows = []
        for p in qs:
            pkg_name = ''
            if p.period_id and getattr(p.period, 'package_id', None):
                pkg_name = p.period.package.name if p.period.package_id else ''
            rows.append(
                [
                    p.payment_date,
                    p.invoice_number or '',
                    p.member.reg_no if p.member_id else '',
                    p.member.name if p.member_id else '',
                    p.member.phone if p.member_id else '',
                    p.payment_type,
                    splits_label(p),
                    pkg_name,
                    p.amount,
                    p.discount_amount if p.discount_amount is not None else '',
                    p.surcharge_amount if p.surcharge_amount is not None else '',
                    p.coupon_code or '',
                    p.cgst_amount,
                    p.sgst_amount,
                    p.rem_amount,
                    p.transaction_id or '',
                    payment_staff_label(p.created_by) if p.created_by_id else '',
                    p.notes or '',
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

    page_obj, page_ctx = _paginate_report(request, qs)

    return render(
        request,
        'members/reports/sales.html',
        {
            **page_ctx,
            'summary': summary,
            'date_from': date_from,
            'date_to': date_to,
            'payment_method': payment_method,
            'payment_type': payment_type,
            'created_by': created_by,
            'category': category,
            'trainer_id': trainer_id,
            'tax': tax,
            'search': search,
            'method_choices': PaymentHistory._meta.get_field('payment_method').choices,
            'type_choices': PaymentHistory.PAYMENT_TYPE_CHOICES,
            'category_choices': MembershipPackage.CATEGORY_CHOICES,
            'staff_choices': _report_staff_choices(),
            'trainers': _report_trainer_choices(),
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def balance_due_report(request):
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view balance due reports.')

    search = (request.GET.get('search') or '').strip()
    date_from = parse_optional_report_date(request.GET.get('from') or request.GET.get('date_from'))
    date_to = parse_optional_report_date(request.GET.get('to') or request.GET.get('date_to'))
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from
    rows, grand_total = balance_due_rows(
        search=search,
        date_from=date_from,
        date_to=date_to,
    )

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
        headers = [
            'Reg No',
            'Member',
            'Phone',
            'Total Due',
            'Payment Date',
            'Payment Amount',
            'Discount',
            'Remaining',
            'Method',
            'Invoice',
            'Coupon',
        ]
        from members.utils.payment_splits import splits_label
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
                        pay.discount_amount if pay.discount_amount is not None else '',
                        pay.rem_amount,
                        splits_label(pay),
                        pay.invoice_number or '',
                        pay.coupon_code or '',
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

    page_obj, page_ctx = _paginate_report(request, rows)

    return render(
        request,
        'members/reports/balance_due.html',
        {
            **page_ctx,
            'grand_total': grand_total,
            'member_count': len(rows),
            'search': search,
            'date_from': date_from,
            'date_to': date_to,
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def due_membership_report(request):
    """Memberships ending in a date window (GymOWl Due Membership Report parity)."""
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view due membership reports.')

    default_from, default_to = default_due_membership_range()
    date_from = parse_report_date(
        request.GET.get('from') or request.GET.get('start_date'),
        default_from,
    )
    date_to = parse_report_date(
        request.GET.get('to') or request.GET.get('end_date'),
        default_to,
    )
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    without_resale = param_truthy(request.GET.get('without_resale'))
    exclude_upcoming = param_truthy(
        request.GET.get('exclude_upcoming') or request.GET.get('exclude_members')
    )
    category = (request.GET.get('category') or '').strip()
    trainer_id = (request.GET.get('trainer') or '').strip()
    search = (request.GET.get('search') or '').strip()

    qs = due_membership_qs(
        date_from=date_from,
        date_to=date_to,
        without_resale=without_resale,
        exclude_upcoming=exclude_upcoming,
        search=search,
        category=category,
        trainer_id=trainer_id,
    )
    display_rows = [due_membership_row(m) for m in qs]
    summary = due_membership_summary(display_rows)

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
        headers = [
            'Reg No',
            'Member',
            'Phone',
            'Plan',
            'Start Date',
            'End Date',
            'Trainer',
            'Price',
            'Discount',
            'Status',
        ]
        export_rows = [
            [
                row['member'].reg_no,
                row['member'].name,
                row['member'].phone or '',
                row['plan'],
                row['start_date'],
                row['end_date'],
                row['trainer_name'],
                row['price'] if row['price'] is not None else '',
                row['discount'] if row['discount'] is not None else '',
                row['status'],
            ]
            for row in display_rows
        ]
        return export_tabular(
            request=request,
            filename_base=f'due_membership_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            date_cols={5, 6},
            sheet_title='Due Membership',
        )

    page_obj, page_ctx = _paginate_report(request, display_rows)

    return render(
        request,
        'members/reports/due_membership.html',
        {
            **page_ctx,
            'display_rows': page_obj.object_list,
            'date_from': date_from,
            'date_to': date_to,
            'without_resale': without_resale,
            'exclude_upcoming': exclude_upcoming,
            'category': category,
            'trainer_id': trainer_id,
            'search': search,
            'category_choices': MembershipPackage.CATEGORY_CHOICES,
            'trainers': _report_trainer_choices(),
            'member_count': summary['member_count'],
            'row_count': summary['row_count'],
            'expected_business': summary['expected_business'],
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def expired_members_report(request):
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view expired member reports.')

    search = (request.GET.get('search') or '').strip()
    date_from = parse_optional_report_date(request.GET.get('from') or request.GET.get('date_from'))
    date_to = parse_optional_report_date(request.GET.get('to') or request.GET.get('date_to'))
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from
    category = (request.GET.get('category') or '').strip()
    trainer_id = (request.GET.get('trainer') or '').strip()
    members = expired_members_qs(
        search=search,
        date_from=date_from,
        date_to=date_to,
        category=category,
        trainer_id=trainer_id,
    )

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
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

    page_obj, page_ctx = _paginate_report(request, members)
    display_rows = [expired_member_row(m) for m in page_obj.object_list]

    return render(
        request,
        'members/reports/expired.html',
        {
            **page_ctx,
            'display_rows': display_rows,
            'search': search,
            'date_from': date_from,
            'date_to': date_to,
            'category': category,
            'trainer_id': trainer_id,
            'category_choices': MembershipPackage.CATEGORY_CHOICES,
            'trainers': _report_trainer_choices(),
            'total_count': page_obj.paginator.count,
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
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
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

    page_obj, page_ctx = _paginate_report(request, qs)

    return render(
        request,
        'members/reports/attendance.html',
        {
            **page_ctx,
            'summary': summary,
            'date_from': date_from,
            'date_to': date_to,
            'status': status,
            'search': search,
            'can_export': _can_export_attendance_reports(request.user),
        },
    )


@login_required
@require_GET
def message_send_log_report(request):
    """Messages sent: TextBee member SMS + WhatsApp expiry/birthday logs."""
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view message reports.')

    default_from, default_to = default_sales_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    search = (request.GET.get('search') or '').strip()
    kind = (request.GET.get('kind') or '').strip().lower()
    rows = message_send_log_rows(
        date_from=date_from,
        date_to=date_to,
        search=search,
        kind=kind,
    )

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
        headers = [
            'Sr No',
            'Mobile Number',
            'Message',
            'Channel',
            'Type',
            'Status',
            'Send',
            'Delivered',
            'Reg No',
            'Member',
            'Reference',
        ]
        export_rows = [
            [
                r.get('sr_no') or '',
                r.get('phone') or '',
                r.get('message') or '',
                r.get('channel') or '',
                r.get('kind') or '',
                r.get('status') or '',
                r.get('sent_at') or '',
                r.get('delivered_at') or '',
                r['member'].reg_no if r.get('member') else '',
                r['member'].name if r.get('member') else '',
                r.get('message_id') or r.get('detail') or '',
            ]
            for r in rows
        ]
        return export_tabular(
            request=request,
            filename_base=f'message_log_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            sheet_title='Message Log',
        )

    page_obj, page_ctx = _paginate_report(request, rows)

    return render(
        request,
        'members/reports/messages.html',
        {
            **page_ctx,
            'date_from': date_from,
            'date_to': date_to,
            'search': search,
            'kind': kind,
            'total_count': page_obj.paginator.count,
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def email_send_log_report(request):
    """Email attempts: member mail, desk sends, owner alerts, and bounces."""
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view email reports.')

    default_from, default_to = default_sales_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    search = (request.GET.get('search') or '').strip()
    kind = (request.GET.get('kind') or '').strip().lower()
    status = (request.GET.get('status') or '').strip().lower()
    rows = email_send_log_rows(
        date_from=date_from,
        date_to=date_to,
        search=search,
        kind=kind,
        status=status,
    )

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
        headers = [
            'Sr No',
            'Email',
            'Subject',
            'Status',
            'Send',
            'Reg No',
            'Member',
            'Type',
            'Channel',
            'Reason',
        ]
        export_rows = [
            [
                r.get('sr_no') or '',
                r.get('email') or '',
                r.get('subject') or '',
                r.get('status') or '',
                r.get('sent_at') or '',
                r['member'].reg_no if r.get('member') else '',
                r['member'].name if r.get('member') else '',
                r.get('kind') or '',
                r.get('channel') or '',
                r.get('detail') or '',
            ]
            for r in rows
        ]
        return export_tabular(
            request=request,
            filename_base=f'email_log_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            sheet_title='Email Log',
        )

    page_obj, page_ctx = _paginate_report(request, rows)

    return render(
        request,
        'members/reports/emails.html',
        {
            **page_ctx,
            'date_from': date_from,
            'date_to': date_to,
            'search': search,
            'kind': kind,
            'status': status,
            'total_count': page_obj.paginator.count,
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def pt_sales_report(request):
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view PT sales reports.')

    default_from, default_to = default_sales_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    trainer_id = (request.GET.get('trainer') or '').strip()
    search = (request.GET.get('search') or '').strip()

    qs = pt_sales_qs(
        date_from=date_from,
        date_to=date_to,
        trainer_id=trainer_id,
        search=search,
    )
    all_rows = [pt_sales_row(m) for m in qs]
    summary = pt_sales_summary(all_rows)

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
        headers = [
            'Trainer',
            'Reg No',
            'Member',
            'Phone',
            'Package',
            'Start',
            'End',
            'Total sessions',
            'Attended sessions',
            'Amount',
            'Invoice',
            'Status',
        ]
        export_rows = [
            [
                r['trainer_name'],
                r['member'].reg_no if r.get('member') else '',
                r['member'].name if r.get('member') else '',
                (r['member'].phone if r.get('member') else '') or '',
                r['package_name'],
                r['start_date'],
                r['end_date'],
                r['total_sessions'] if r['total_sessions'] is not None else '',
                '',
                r['amount'],
                r['invoice'],
                r['status'],
            ]
            for r in all_rows
        ]
        return export_tabular(
            request=request,
            filename_base=f'pt_sales_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            date_cols={6, 7},
            sheet_title='PT Sales',
        )

    page_obj, page_ctx = _paginate_report(request, all_rows)
    return render(
        request,
        'members/reports/pt_sales.html',
        {
            **page_ctx,
            'summary': summary,
            'date_from': date_from,
            'date_to': date_to,
            'trainer_id': trainer_id,
            'search': search,
            'trainers': _report_trainer_choices(),
            'can_export': _can_export_payment_reports(request.user),
        },
    )


@login_required
@require_GET
def referral_report(request):
    if not _can_view_payment_reports(request.user):
        raise PermissionDenied('You do not have permission to view referral reports.')

    default_from, default_to = default_sales_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    search = (request.GET.get('search') or '').strip()
    status = (request.GET.get('status') or '').strip()
    rows = referral_report_rows(
        date_from=date_from,
        date_to=date_to,
        search=search,
        status=status,
    )

    fmt = _export_format(request)
    if fmt in {'xlsx', 'csv'}:
        gated = _begin_file_export(request)
        if gated is not None:
            return gated
        headers = [
            'Member',
            'Reg No',
            'Phone',
            'Email',
            'Date of referral',
            'Referred by',
            'Referrer reg',
            'Referral type',
        ]
        export_rows = [
            [
                r['member'].name if r.get('member') else '',
                r['member'].reg_no if r.get('member') else '',
                (r['member'].phone if r.get('member') else '') or '',
                r.get('email') or '',
                r.get('referral_date'),
                r['referrer'].name if r.get('referrer') else '',
                r['referrer'].reg_no if r.get('referrer') else '',
                r.get('referral_type') or '',
            ]
            for r in rows
        ]
        return export_tabular(
            request=request,
            filename_base=f'referrals_{date_from.isoformat()}_{date_to.isoformat()}',
            headers=headers,
            rows=export_rows,
            fmt=fmt,
            sheet_title='Referrals',
        )

    page_obj, page_ctx = _paginate_report(request, rows)

    return render(
        request,
        'members/reports/referrals.html',
        {
            **page_ctx,
            'date_from': date_from,
            'date_to': date_to,
            'search': search,
            'status': status,
            'status_choices': MemberReferralReward.STATUS_CHOICES,
            'total_count': page_obj.paginator.count,
            'can_export': _can_export_payment_reports(request.user),
        },
    )
