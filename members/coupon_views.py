"""Coupon Management hub + Coupon usage report (GymOWl parity)."""

from __future__ import annotations

import csv
import logging
import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from members.audit_utils import log_activity, log_audit
from members.enhanced_permissions import (
    ensure_coupon_role_permissions,
    has_model_permission,
)
from members.forms import CouponForm
from members.models import Coupon, PaymentHistory
from members.utils.client_messages import client_safe_error
from members.utils.email_helpers import get_logged_in_user_email, get_otp_emails
from members.utils.mail import send_system_mail
from members.utils.report_queries import default_sales_range, parse_report_date

logger = logging.getLogger(__name__)

COUPON_EXPORT_OTP_SESSION = 'coupon_export_otp'
COUPON_EXPORT_OTP_TIME_SESSION = 'coupon_export_otp_time'
COUPON_EXPORT_OTP_TTL_MINUTES = 5


def _can_view(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Coupon', 'view')
        or has_model_permission(user, 'PaymentHistory', 'view')
    )


def _can_add(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'Coupon', 'add')


def _can_change(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'Coupon', 'change')


def _can_delete(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'Coupon', 'delete')


@login_required
@require_http_methods(['GET'])
def coupon_list(request):
    ensure_coupon_role_permissions()
    if not _can_view(request.user):
        raise PermissionDenied('You do not have permission to view coupons.')

    # Refresh expired statuses for active past-due coupons (batch-safe)
    today = timezone.now().date()
    Coupon.objects.filter(status=Coupon.STATUS_ACTIVE, valid_until__lt=today).update(
        status=Coupon.STATUS_EXPIRED
    )

    search = (request.GET.get('q') or '').strip()
    discount_type = (request.GET.get('type') or '').strip().lower()
    status = (request.GET.get('status') or '').strip().lower()
    date_raw = (request.GET.get('valid_until') or '').strip()

    qs = Coupon.objects.all()
    if search:
        qs = qs.filter(
            Q(code__icontains=search) | Q(description__icontains=search)
        )
    if discount_type in dict(Coupon.DISCOUNT_TYPE_CHOICES):
        qs = qs.filter(discount_type=discount_type)
    if status in dict(Coupon.STATUS_CHOICES):
        qs = qs.filter(status=status)
    if date_raw:
        try:
            from datetime import date as date_cls

            parts = date_raw.replace('/', '-').split('-')
            if len(parts) == 3:
                # Accept YYYY-MM-DD or DD-MM-YYYY
                if len(parts[0]) == 4:
                    until = date_cls(int(parts[0]), int(parts[1]), int(parts[2]))
                else:
                    until = date_cls(int(parts[2]), int(parts[1]), int(parts[0]))
                qs = qs.filter(valid_until=until)
        except (TypeError, ValueError):
            pass

    page_obj = Paginator(qs.order_by('-created_at', '-pk'), 25).get_page(
        request.GET.get('page')
    )
    for coupon in page_obj:
        coupon.used_count = coupon.redemption_count()
        coupon.remaining = max(coupon.max_redemptions - coupon.used_count, 0)

    return render(
        request,
        'members/coupons/list.html',
        {
            'page_obj': page_obj,
            'search': search,
            'discount_type': discount_type,
            'status': status,
            'valid_until': date_raw,
            'type_choices': Coupon.DISCOUNT_TYPE_CHOICES,
            'status_choices': Coupon.STATUS_CHOICES,
            'can_add': _can_add(request.user),
            'can_change': _can_change(request.user),
            'can_delete': _can_delete(request.user),
            'can_export': _can_export_coupons(request.user),
            'total_count': page_obj.paginator.count,
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def coupon_add(request):
    if not _can_add(request.user):
        raise PermissionDenied('You do not have permission to add coupons.')

    form = CouponForm(
        request.POST or None,
        initial={
            'valid_until': timezone.now().date(),
            'status': Coupon.STATUS_ACTIVE,
            'max_redemptions': 1,
        },
    )
    if request.method == 'POST' and form.is_valid():
        try:
            coupon = form.save(commit=False)
            coupon.created_by = request.user
            coupon.save()
            messages.success(request, f'Coupon {coupon.code} created.')
            return redirect('members:coupon_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='save this coupon'))

    return render(
        request,
        'members/coupons/form.html',
        {'form': form, 'title': 'Add coupon', 'is_edit': False},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def coupon_edit(request, pk):
    if not _can_change(request.user):
        raise PermissionDenied('You do not have permission to edit coupons.')

    coupon = get_object_or_404(Coupon, pk=pk)
    form = CouponForm(request.POST or None, instance=coupon)
    if request.method == 'POST' and form.is_valid():
        try:
            form.save()
            messages.success(request, f'Coupon {coupon.code} updated.')
            return redirect('members:coupon_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='update this coupon'))

    return render(
        request,
        'members/coupons/form.html',
        {'form': form, 'title': f'Edit coupon {coupon.code}', 'is_edit': True, 'coupon': coupon},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def coupon_delete(request, pk):
    if not _can_delete(request.user):
        raise PermissionDenied('You do not have permission to delete coupons.')

    coupon = get_object_or_404(Coupon, pk=pk)
    if request.method == 'POST':
        code = coupon.code
        try:
            coupon.delete()
            messages.success(request, f'Coupon {code} deleted.')
            return redirect('members:coupon_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='delete this coupon'))

    return render(
        request,
        'members/coupons/confirm_delete.html',
        {'coupon': coupon},
    )


@login_required
@require_POST
def coupon_toggle_status(request, pk):
    if not _can_change(request.user):
        raise PermissionDenied('You do not have permission to change coupon status.')

    coupon = get_object_or_404(Coupon, pk=pk)
    coupon.refresh_expired_status(save=True)
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    if coupon.status == Coupon.STATUS_EXPIRED:
        info_msg = f'{coupon.code} is expired and cannot be reactivated from here. Extend Valid until, then set Active.'
        if is_ajax:
            return JsonResponse({'ok': False, 'error': info_msg})
        messages.info(request, info_msg)
        return redirect('members:coupon_list')

    if coupon.status == Coupon.STATUS_ACTIVE:
        coupon.status = Coupon.STATUS_DEACTIVATED
        msg = f'{coupon.code} deactivated.'
    else:
        if coupon.valid_until < timezone.now().date():
            coupon.status = Coupon.STATUS_EXPIRED
            coupon.save(update_fields=['status', 'updated_at'])
            info_msg = f'{coupon.code} is past its valid date — marked expired.'
            if is_ajax:
                return JsonResponse({'ok': False, 'error': info_msg})
            messages.info(request, info_msg)
            return redirect('members:coupon_list')
        coupon.status = Coupon.STATUS_ACTIVE
        msg = f'{coupon.code} activated.'
    coupon.save(update_fields=['status', 'updated_at'])
    if is_ajax:
        return JsonResponse({'ok': True, 'status': coupon.status, 'msg': msg})
    messages.success(request, msg)
    return redirect('members:coupon_list')


def _can_export_coupons(user) -> bool:
    """Catalog / report CSV downloads: gym owners only."""
    from members.utils.owner_export import is_gym_owner_exporter

    return is_gym_owner_exporter(user)


def _coupon_export_recipients(request) -> list[str]:
    """OTP goes to owner emails only — never staff inboxes."""
    from members.utils.owner_export import owner_export_otp_recipients

    return owner_export_otp_recipients()


def _clear_coupon_export_otp(request) -> None:
    request.session.pop(COUPON_EXPORT_OTP_SESSION, None)
    request.session.pop(COUPON_EXPORT_OTP_TIME_SESSION, None)


def _build_coupon_catalog_csv() -> HttpResponse:
    qs = Coupon.objects.all().order_by('-created_at', '-pk')
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="coupon-catalog.csv"'
    writer = csv.writer(response)
    writer.writerow([
        'Coupon Code',
        'Description',
        'Discount Type',
        'Value',
        'Valid Until',
        'Status',
        'Max Redemptions',
        'Used',
        'Remaining',
        'Created At',
    ])
    for coupon in qs:
        used = coupon.redemption_count()
        writer.writerow([
            coupon.code,
            coupon.description,
            coupon.get_discount_type_display(),
            coupon.value,
            coupon.valid_until.isoformat() if coupon.valid_until else '',
            coupon.get_status_display(),
            coupon.max_redemptions,
            used,
            max(coupon.max_redemptions - used, 0),
            coupon.created_at.isoformat() if coupon.created_at else '',
        ])
    return response


@login_required
@require_http_methods(['GET', 'POST'])
def coupon_export_request_otp(request):
    """Send a short-lived OTP, then show the verify form (GymOWl export gate)."""
    ensure_coupon_role_permissions()
    if not _can_export_coupons(request.user):
        raise PermissionDenied('Only gym owners can export coupons.')

    recipients = _coupon_export_recipients(request)
    if not recipients:
        messages.error(
            request,
            'No email is configured for verification codes. '
            'Add your email on your staff profile, or set the OTP email setting.',
        )
        return redirect('members:coupon_list')

    otp = f'{random.randint(100000, 999999)}'
    request.session[COUPON_EXPORT_OTP_SESSION] = otp
    request.session[COUPON_EXPORT_OTP_TIME_SESSION] = timezone.now().isoformat()

    email_sent = False
    try:
        send_system_mail(
            subject='Verification code for coupon catalog export',
            message=(
                f'Your verification code for downloading the coupon catalog is: {otp}\n\n'
                f'This code expires in {COUPON_EXPORT_OTP_TTL_MINUTES} minutes.'
            ),
            recipient_list=recipients,
            fail_silently=False,
        )
        email_sent = True
        messages.info(
            request,
            'We sent a verification code to your email. Enter it below to download the catalog.',
        )
    except Exception:
        logger.exception('Coupon catalog export OTP email failed')
        if not settings.DEBUG:
            _clear_coupon_export_otp(request)
            messages.error(
                request,
                'Could not send the verification code. Please try again in a moment.',
            )
            return redirect('members:coupon_list')
        messages.warning(
            request,
            'Email could not be sent. For local testing, your code is shown below.',
        )

    if settings.DEBUG:
        logger.info('DEBUG coupon export OTP=%s recipients=%s sent=%s', otp, recipients, email_sent)
        messages.warning(
            request,
            f'For local testing, your code is {otp}.',
        )

    return render(
        request,
        'members/coupons/export_otp.html',
        {'otp_pending': True, 'debug_otp': otp if settings.DEBUG else None},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def coupon_export_verify(request):
    """Validate OTP and stream coupon-catalog.csv; reject invalid / expired codes."""
    ensure_coupon_role_permissions()
    if not _can_export_coupons(request.user):
        raise PermissionDenied('Only gym owners can export coupons.')

    if request.method != 'POST':
        return redirect('members:coupon_export_request_otp')

    entered = (request.POST.get('otp') or '').strip()
    session_otp = request.session.get(COUPON_EXPORT_OTP_SESSION)
    otp_time_str = request.session.get(COUPON_EXPORT_OTP_TIME_SESSION)

    if not session_otp or not otp_time_str:
        messages.error(request, 'No verification code is pending. Request a new code to continue.')
        return redirect('members:coupon_export_request_otp')

    try:
        otp_time = timezone.datetime.fromisoformat(otp_time_str)
        if timezone.is_naive(otp_time):
            otp_time = timezone.make_aware(otp_time, timezone.get_current_timezone())
    except ValueError:
        _clear_coupon_export_otp(request)
        messages.error(request, 'The verification session is invalid. Request a new code.')
        return redirect('members:coupon_export_request_otp')

    if timezone.now() - otp_time > timedelta(minutes=COUPON_EXPORT_OTP_TTL_MINUTES):
        _clear_coupon_export_otp(request)
        messages.error(request, 'That code has expired. Request a new one to continue.')
        return redirect('members:coupon_export_request_otp')

    if entered != session_otp:
        messages.error(request, 'That code is incorrect. Check the email and try again.')
        return render(
            request,
            'members/coupons/export_otp.html',
            {'otp_pending': True},
        )

    _clear_coupon_export_otp(request)
    row_count = Coupon.objects.count()
    log_audit(
        model_name='Coupon',
        object_id='catalog',
        action='EXPORT',
        before_data=None,
        after_data={'format': 'csv', 'row_count': row_count},
        user=request.user,
        request=request,
        reason='Exported coupon catalog CSV after OTP verification',
    )
    log_activity(
        user=request.user,
        action='Coupon Catalog Exported',
        description=f'Exported coupon catalog CSV ({row_count} row{"s" if row_count != 1 else ""})',
        request=request,
        additional_data={'format': 'csv', 'row_count': row_count},
    )
    return _build_coupon_catalog_csv()


@login_required
@require_http_methods(['GET'])
def coupon_report(request):
    ensure_coupon_role_permissions()
    if not _can_view(request.user):
        raise PermissionDenied('You do not have permission to view the coupon report.')

    default_from, default_to = default_sales_range()
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), default_to)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    search = (request.GET.get('q') or '').strip()
    discount_type = (request.GET.get('type') or '').strip().lower()
    export = (request.GET.get('export') or '').strip().lower() == 'csv'

    qs = (
        PaymentHistory.objects.filter(
            refers_to__isnull=True,
            payment_date__gte=date_from,
            payment_date__lte=date_to,
        )
        .exclude(coupon_code='')
        .select_related('member', 'coupon')
        .order_by('-payment_date', '-pk')
    )
    if search:
        qs = qs.filter(
            Q(coupon_code__icontains=search)
            | Q(member__name__icontains=search)
            | Q(member__reg_no__icontains=search)
            | Q(invoice_number__icontains=search)
        )
    if discount_type in dict(Coupon.DISCOUNT_TYPE_CHOICES):
        qs = qs.filter(coupon__discount_type=discount_type)

    if export:
        from members.utils.owner_export import gate_owner_otp_file_export

        gated = gate_owner_otp_file_export(request)
        if gated is not None:
            return gated
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="coupon-report.csv"'
        writer = csv.writer(response)
        writer.writerow([
            'Member', 'Reg No', 'Coupon Code', 'Coupon Type', 'Apply Date',
            'Amount', 'Discount', 'Invoice No',
        ])
        for row in qs:
            writer.writerow([
                row.member.name if row.member_id else '',
                row.member.reg_no if row.member_id else '',
                row.coupon_code,
                row.coupon.get_discount_type_display() if row.coupon_id else '',
                row.payment_date.isoformat() if row.payment_date else '',
                row.amount,
                row.discount_amount or '',
                row.invoice_number or '',
            ])
        return response

    totals = qs.aggregate(
        paid=Coalesce(Sum('amount'), Decimal('0')),
        discounted=Coalesce(Sum('discount_amount'), Decimal('0')),
    )
    from members.utils.report_pagination import paginate_report

    page_obj, page_ctx = paginate_report(request, qs)

    return render(
        request,
        'members/coupons/report.html',
        {
            **page_ctx,
            'date_from': date_from,
            'date_to': date_to,
            'search': search,
            'discount_type': discount_type,
            'type_choices': Coupon.DISCOUNT_TYPE_CHOICES,
            'total_paid': totals['paid'],
            'total_discount': totals['discounted'],
            'row_count': qs.count(),
            'can_export': _can_export_coupons(request.user),
        },
    )
