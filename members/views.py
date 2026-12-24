import io
import zipfile
import re
import os
import tempfile
import random
import logging
from datetime import timedelta, date, datetime
from decimal import Decimal
from urllib.parse import quote
import json

from django.utils import timezone
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods, require_POST
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.urls import reverse_lazy, reverse
from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.core.exceptions import PermissionDenied
from django.contrib.auth.mixins import LoginRequiredMixin
from django_filters.views import FilterView
from members.utils.mail import send_system_mail
from django.db import transaction
from django.db.models import (
    Sum, Avg, Count, F, Func, Value, IntegerField, Prefetch, Min, Max,
    OuterRef, Subquery, Q, DateField, DecimalField, ExpressionWrapper,
    Case, When, Exists
)
from django.db.models.functions import TruncMonth, Substr, Length, Cast, Coalesce, Least, Replace
from django.views.generic import DetailView, UpdateView, DeleteView

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
from dateutil.relativedelta import relativedelta

from .models import Member, MemberMembership, PaymentHistory, BackupEvent, AuditLog, ActivityLog, Role, UserRole, PermissionMatrix, MemberBodyProfile, MemberPlan
from .forms import MemberForm, PaymentHistoryForm, RenewalForm, PaymentRefundForm, EditMembershipForm, TransferMembershipForm, TransferQuickMemberForm, UpgradeMembershipForm, AddonDaysForm, FreezeMembershipForm, MemberBodyProfileForm, BulkBccEmailForm
from .filters import MemberFilter, DueRenewalMemberFilter, ExpiredMemberFilter, ActiveMemberFilter
from members import excel_utils as members_utils
from members.utils.email_helpers import get_backup_emails
from gym_manager.brand import gym_name, excel_otp_emails
from .membership_utils import (
    get_membership_status_data,
    get_member_list_annotations,
    get_member_list_queryset_filters,
    apply_member_list_sort,
    default_member_list_sort,
    member_sort_choices,
    normalize_member_sort,
    member_list_needs_annotations,
)
import pyzipper
import msoffcrypto
from .custom_login_view import custom_login_view
from .audit_utils import log_audit, log_activity, audit_action, track_user_activity
from .enhanced_permissions import can_renew_member_sale, has_model_permission
from .email_verification_views import (
    member_email_otp_enabled,
    session_email_is_verified,
)

# Global helper function for natural sorting
def natural_sort_key(s):
    if s is None: # Handle None reg_no if it can occur
        return []
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', str(s))]


def _apply_member_photo_from_form(request, form, member):
    """Handle optional photo upload / webcam data URL / clear after member is saved.

    Returns 'cleared', 'updated', 'failed', or None if no photo action.
    """
    from django.conf import settings as dj_settings

    if not getattr(dj_settings, 'MEMBER_PHOTOS_ENABLED', False):
        return None

    from members.utils.member_photos import (
        save_member_photo_from_upload,
        clear_member_photo,
        decode_data_url_to_content_file,
    )

    if form.cleaned_data.get('clear_photo'):
        _, warning = clear_member_photo(member)
        if warning:
            messages.warning(request, warning)
        return 'cleared'

    uploaded = form.cleaned_data.get('photo') or request.FILES.get('photo')
    data_url = (form.cleaned_data.get('photo_data') or '').strip()
    if data_url:
        decoded = decode_data_url_to_content_file(data_url)
        if decoded is not None:
            uploaded = decoded
    if not uploaded:
        return None

    ok, message = save_member_photo_from_upload(member, uploaded)
    if not ok:
        messages.error(request, message or 'Photo was not saved.')
        return 'failed'
    if message:
        messages.warning(request, message)
    return 'updated'


# Create your views here.

# Use FilterView for the list view
class MemberListView(LoginRequiredMixin, FilterView):
    model = Member
    queryset = Member.objects.all()
    template_name = 'members/member_list.html'
    context_object_name = 'members'
    paginate_by = 10
    login_url = '/accounts/login/'  # Redirect to custom login page

    def dispatch(self, request, *args, **kwargs):
        if not has_model_permission(request.user, 'Member', 'view'):
            raise PermissionDenied("You do not have permission to view members.")
        return super().dispatch(request, *args, **kwargs)

    def get_filterset_class(self):
        # Determine page type from URL or extra_context
        extra_context = getattr(self, 'extra_context', None) or {}
        page_type = extra_context.get('page_type')
        
        # Fall back to request parameter if not in context (legacy support)
        if not page_type:
            page_type = self.request.GET.get('status')
            
        if page_type == 'renewal':
            return DueRenewalMemberFilter
        elif page_type == 'expired':
            return ExpiredMemberFilter
        elif page_type == 'active':
            return ActiveMemberFilter
        return MemberFilter

    def get_filterset(self, filterset_class):
        return filterset_class(self.request.GET, queryset=self.get_queryset())

    def get(self, request, *args, **kwargs):
        # Get the page type from extra_context or query params, safely handling None cases
        extra_context = getattr(self, 'extra_context', None) or {}
        page_type = extra_context.get('page_type') or request.GET.get('status')
        
        # If status is renewal and no months parameter, set default to 2 months
        if page_type == 'renewal' and 'months' not in request.GET:
            request.GET = request.GET.copy()
            request.GET['months'] = '2'
            
        self.filterset_class = self.get_filterset_class()
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        queryset = super().get_queryset()
        page_type = self.extra_context.get('page_type') if self.extra_context else None
        sort_by = self.request.GET.get('sort')

        # Prefetch memberships for list badges (avoid N+1). Payments only when outstanding.
        prefetches = [
            Prefetch('memberships', queryset=MemberMembership.objects.order_by('-end_date')),
        ]
        if page_type == 'outstanding':
            prefetches.append('payments')
        queryset = queryset.prefetch_related(*prefetches)

        # Skip heavy Exists/Subquery annotations unless page filter or sort needs them
        if member_list_needs_annotations(page_type, sort_by):
            queryset = queryset.annotate(**get_member_list_annotations())

        # Apply page-specific filters using centralized utility
        filters = get_member_list_queryset_filters(page_type, self.request.GET.get('months'))
        if filters:
            queryset = queryset.filter(**filters)

        if page_type == 'outstanding':
            queryset = queryset.annotate(
                total_outstanding=Coalesce(
                    Sum(
                        'payments__rem_amount',
                        filter=Q(
                            payments__rem_amount__gt=0,
                            payments__refers_to__isnull=True,
                        ),
                    ),
                    Value(0),
                    output_field=DecimalField(max_digits=12, decimal_places=2),
                ),
            ).distinct()

        return apply_member_list_sort(queryset, sort_by, page_type)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get page type from extra_context if available, otherwise from query params
        extra_context = getattr(self, 'extra_context', None) or {}
        page_type = extra_context.get('page_type') or self.request.GET.get('status')
        
        context['current_sort'] = normalize_member_sort(
            self.request.GET.get('sort'), page_type
        )
        context['sort_choices'] = member_sort_choices(page_type)
        context['default_sort'] = default_member_list_sort(page_type)
        get = self.request.GET
        # Birthday is a segment; default sort alone should not force More filters open
        context['more_filters_open'] = bool(
            get.get('membership_plan')
            or get.get('reg_no_series')
            or get.get('program_type')
            or get.get('gender')
            or get.get('without_resale')
            or (
                get.get('sort')
                and get.get('sort') != context['default_sort']
            )
        )
        filter_params = self.request.GET.copy()
        if 'page' in filter_params:
            del filter_params['page']
        # Keep sort in pagination links even when using the page default
        if 'sort' not in filter_params:
            filter_params['sort'] = context['current_sort']
            
        # Save page type in context
        context['page_type'] = page_type
        
        # Set the clear_url appropriately based on page type
        if page_type == 'active':
            context['clear_url'] = 'members:active_members'
        elif page_type == 'renewal':
            context['clear_url'] = 'members:renewal_members'
        elif page_type == 'expired':
            context['clear_url'] = 'members:expired_members'
        elif page_type == 'outstanding':
            context['clear_url'] = 'members:incomplete_info_members'
        else:
            context['clear_url'] = 'members:member_list'
            
        context['filter_params'] = filter_params.urlencode()
        # Add WhatsApp links for each member with error handling
        members = context['members']
        whatsapp_links = {}
        for m in members:
            try:
                whatsapp_links[m.pk] = get_whatsapp_reminder_link(m)
            except Exception as e:
                # Fallback to an alert in case of unexpected errors
                whatsapp_links[m.pk] = "javascript:alert('Could not open WhatsApp for this member. Please try again.');"
        
        context['whatsapp_links'] = whatsapp_links
        
        # Add birthday WhatsApp links for members with birthdays today
        birthday_whatsapp_links = {}
        today = timezone.now().date()
        for m in members:
            try:
                if m.dob and m.dob.day == today.day and m.dob.month == today.month:
                    birthday_whatsapp_links[m.pk] = get_whatsapp_birthday_link(m)
            except Exception as e:
                birthday_whatsapp_links[m.pk] = "javascript:alert('Could not open birthday WhatsApp for this member. Please try again.');"
        
        context['birthday_whatsapp_links'] = birthday_whatsapp_links
        context['today'] = today

        if page_type == 'outstanding':
            member_ids = [m.pk for m in context.get('members', [])]
            pending_qs = PaymentHistory.objects.filter(
                member_id__in=member_ids,
                rem_amount__gt=0,
                refers_to__isnull=True,
            ).select_related('period').order_by('-payment_date', '-pk')
            pending_by_member = {}
            for payment in pending_qs:
                pending_by_member.setdefault(payment.member_id, []).append(payment)
            context['pending_payments_by_member'] = pending_by_member

        return context

class MemberDetailView(LoginRequiredMixin, DetailView):
    model = Member
    queryset = Member.objects.all()
    template_name = 'members/member_detail.html'
    context_object_name = 'member'
    login_url = '/accounts/login/'  # Redirect to custom login page

    def dispatch(self, request, *args, **kwargs):
        if not has_model_permission(request.user, 'Member', 'view'):
            raise PermissionDenied("You do not have permission to view members.")
        from members.profile_sections import resolve_section
        self.profile_section = resolve_section(kwargs.get('section'))
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                Prefetch(
                    'memberships',
                    queryset=MemberMembership.objects.select_related(
                        'assigned_trainer',
                        'trainer',
                        'transferred_to',
                        'transferred_from',
                        'package',
                    ).order_by(
                        '-end_date', '-pk'
                    ),
                ),
                Prefetch(
                    'payments',
                    queryset=PaymentHistory.objects.select_related(
                        'created_by', 'clears_payment',
                    ).order_by(
                        'payment_date', 'pk'
                    ),
                ),
            )
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            context['whatsapp_link'] = get_whatsapp_reminder_link(self.object)
        except Exception as e:
            # Fallback to an alert in case of unexpected errors
            context['whatsapp_link'] = "javascript:alert('Could not open WhatsApp for this member. Please try again.');"
        
        # Get current date for reference
        today = timezone.now().date()
        context['current_date'] = today
        context['today'] = today  # Also set 'today' for template compatibility
        
        # Build history from prefetched memberships/payments (no per-period queries)
        periods = sorted(
            self.object.memberships.all(),
            key=lambda p: (p.start_date or today, p.pk or 0),
            reverse=True,
        )
        payments = list(self.object.payments.all())
        history = []
        for p in periods:
            payment = next((pay for pay in payments if pay.payment_date == p.start_date), None)
            history.append({'period': p, 'payment': payment})
        context['renewal_history'] = history
        
        # Use centralized membership status utility
        membership_status = get_membership_status_data(self.object)
        context['membership_status'] = membership_status

        # Earliest Gym/GP membership from prefetch cache
        gp_periods = [
            m for m in self.object.memberships.all()
            if m.membership_type == 'Gym' and m.program_type == 'GP'
        ]
        original_membership = sorted(
            gp_periods,
            key=lambda m: (m.start_date or today, m.pk or 0),
        )[0] if gp_periods else None
        
        original_payment = None
        if original_membership:
            gym_pays = [p for p in payments if getattr(p, 'payment_type', None) == 'GYM']
            original_payment = next(
                (p for p in gym_pays if p.payment_date == original_membership.start_date),
                None,
            )
            if not original_payment and gym_pays:
                original_payment = gym_pays[0]
        elif payments:
            original_payment = payments[0]
            
        context['original_membership'] = original_membership
        context['original_payment'] = original_payment
        
        # Payments: paginate from prefetched list (no extra COUNT/aggregate round-trips)
        from django.core.paginator import Paginator
        payments_list = list(payments)
        payments_newest = sorted(
            payments_list,
            key=lambda p: (p.payment_date or today, p.pk or 0),
            reverse=True,
        )
        paginator = Paginator(payments_newest, 10)
        page_number = self.request.GET.get('page')
        context['ordered_payments'] = paginator.get_page(page_number)

        refunds_count = sum(1 for p in payments_list if getattr(p, 'refers_to_id', None))
        total_amount = sum((p.amount or 0) for p in payments_list)
        last_payment = payments_newest[0] if payments_newest else None
        context['payment_stats'] = {
            'total_count': len(payments_list),
            'total_amount': total_amount,
            'refunds_count': refunds_count,
            'last_payment_date': getattr(last_payment, 'payment_date', None),
        }

        # Attendance: one fetch covering month + period window, count in Python
        from .models import AttendanceRecord
        from datetime import timedelta
        today = timezone.now().date()
        month_start = today.replace(day=1)

        gp_period = None
        status_gp = membership_status.get('current_gp') or []
        if status_gp:
            gp_period = status_gp[0]
        else:
            future_gp = membership_status.get('future_gp') or []
            if future_gp:
                gp_period = future_gp[0]
            else:
                gp_period = membership_status.get('latest_expired_gp')
        if gp_period is None:
            dated_gp = [
                m for m in self.object.memberships.all()
                if m.membership_type == 'Gym'
                and m.program_type == 'GP'
                and m.start_date
                and m.end_date
            ]
            if dated_gp:
                gp_period = sorted(
                    dated_gp,
                    key=lambda m: (m.end_date or today, m.pk or 0),
                    reverse=True,
                )[0]

        attend_from = today - timedelta(days=30)
        if month_start < attend_from:
            attend_from = month_start
        period_range_end = None
        if gp_period and gp_period.start_date and gp_period.end_date:
            if today >= gp_period.start_date:
                period_range_end = min(today, gp_period.end_date)
                if gp_period.start_date < attend_from:
                    attend_from = gp_period.start_date

        attendance_rows = list(
            AttendanceRecord.objects.filter(
                member=self.object,
                date__gte=attend_from,
                date__lte=today,
            ).order_by('-date')
        )
        recent_attendance = [r for r in attendance_rows if r.date >= today - timedelta(days=30)][:30]
        present_this_month = sum(
            1 for r in attendance_rows
            if r.date >= month_start and r.status == AttendanceRecord.STATUS_PRESENT
        )
        absent_this_month = sum(
            1 for r in attendance_rows
            if r.date >= month_start and r.status == AttendanceRecord.STATUS_ABSENT
        )

        attendance_period = {
            'period': gp_period,
            'present': 0,
            'absent': 0,
            'elapsed_days': 0,
            'total_days': 0,
            'start': None,
            'end': None,
        }
        if gp_period and gp_period.start_date and gp_period.end_date:
            start = gp_period.start_date
            end = gp_period.end_date
            total_days = (end - start).days + 1
            if today < start:
                elapsed_days = 0
                present_in_period = 0
                absent_in_period = 0
            else:
                range_end = period_range_end or min(today, end)
                elapsed_days = (range_end - start).days + 1
                present_in_period = sum(
                    1 for r in attendance_rows
                    if start <= r.date <= range_end
                    and r.status == AttendanceRecord.STATUS_PRESENT
                )
                absent_in_period = sum(
                    1 for r in attendance_rows
                    if start <= r.date <= range_end
                    and r.status == AttendanceRecord.STATUS_ABSENT
                )
            attendance_period = {
                'period': gp_period,
                'present': present_in_period,
                'absent': absent_in_period,
                'elapsed_days': elapsed_days,
                'total_days': total_days,
                'start': start,
                'end': end,
            }

        from .models import PunchLog
        from members.utils.attendance_calendar import build_attendance_calendar
        from members.utils.punch_ingest import (
            member_has_active_membership,
            member_has_frozen_membership,
            verify_label,
        )

        recent_punches = list(
            PunchLog.objects.filter(member=self.object)
            .order_by('-punched_at')[:20]
        )
        from members.models import Device as _Device
        _dev_map = {d.serial_number: d for d in _Device.objects.filter(is_active=True)}
        for punch in recent_punches:
            punch.verify_label = verify_label(punch.verify_type)
            dev = _dev_map.get(punch.device_sn or '')
            if dev:
                punch.device_label = (dev.name or dev.serial_number or '').split('(')[0].strip()
                punch.device_role = dev.device_type or ''
            else:
                punch.device_label = punch.device_sn or '—'
                punch.device_role = ''

        attendance_calendar = build_attendance_calendar(self.object, days=30, today=today)

        context['recent_attendance'] = recent_attendance
        context['recent_punches'] = recent_punches
        context['attendance_calendar'] = attendance_calendar
        context['device_pin'] = self.object.terminal_pin
        context['membership_active_today'] = member_has_active_membership(self.object, today)
        context['membership_frozen_today'] = member_has_frozen_membership(self.object, today)
        context['attendance_present_month'] = present_this_month
        context['attendance_absent_month'] = absent_this_month
        context['attendance_period'] = attendance_period
        context['can_view_attendance'] = has_model_permission(
            self.request.user, 'AttendanceRecord', 'view'
        )

        if original_membership:
            context['original_start_date'] = original_membership.start_date
            context['original_end_date'] = original_membership.end_date
        else:
            context['original_start_date'] = None
            context['original_end_date'] = None

        # Prefetch cache — sort in Python (avoid memberships.order_by SQL)
        all_memberships = sorted(
            list(self.object.memberships.all()),
            key=lambda m: (m.start_date or today, m.pk or 0),
            reverse=True,
        )
        context['all_memberships'] = all_memberships
        active_bucket = []
        past_bucket = []
        upcoming_bucket = []
        freeze_bucket = []
        for m in all_memberships:
            if m.transferred_to_id or m.transferred_from_id:
                continue
            status_label = m.get_status()
            if status_label == 'Upcoming':
                upcoming_bucket.append(m)
            elif status_label == 'Expired':
                past_bucket.append(m)
            elif m.is_suspended or m.freeze_pending or status_label == 'Frozen':
                freeze_bucket.append(m)
            elif status_label in ('Active', 'Expiring Soon'):
                start_ok = not m.start_date or m.start_date <= today
                end_ok = not m.end_date or m.end_date >= today
                if start_ok and end_ok:
                    active_bucket.append(m)
                elif m.end_date and m.end_date < today:
                    past_bucket.append(m)
            elif status_label == 'Unknown':
                active_bucket.append(m)
        context['membership_tabs_active'] = active_bucket
        context['membership_tabs_past'] = past_bucket
        context['membership_tabs_upcoming'] = upcoming_bucket
        context['membership_tabs_freeze'] = freeze_bucket
        transferred_away = [m for m in all_memberships if m.transferred_to_id]
        transferred_in = [m for m in all_memberships if m.transferred_from_id]
        context['transferred_away_memberships'] = transferred_away
        context['transferred_in_memberships'] = transferred_in
        context['has_transferred_memberships'] = bool(transferred_away or transferred_in)
        context['transferred_memberships_count'] = len(transferred_away) + len(transferred_in)

        membership_whatsapp_links = {}
        for membership in all_memberships:
            try:
                membership_whatsapp_links[membership.pk] = get_whatsapp_reminder_link_for_membership(
                    self.object, membership
                )
            except Exception as e:
                membership_whatsapp_links[membership.pk] = (
                    "javascript:alert('Could not open WhatsApp for this member. Please try again.');"
                )
        context['membership_whatsapp_links'] = membership_whatsapp_links

        # Activity modal only (audit list unused in template). Cheaper than name icontains.
        can_view_member_logs = (
            has_model_permission(self.request.user, 'ActivityLog', 'view')
            or has_model_permission(self.request.user, 'AuditLog', 'view')
        )
        context['can_view_member_logs'] = can_view_member_logs
        context['member_audit_logs'] = []
        if can_view_member_logs:
            from .models import ActivityLog
            from django.db.models import Q

            reg = (self.object.reg_no or '').strip()
            activity_q = Q(description__icontains=f'member {self.object.pk}')
            if reg:
                activity_q |= Q(description__icontains=reg)
            context['member_activity_logs'] = list(
                ActivityLog.objects.filter(activity_q)
                .select_related('user')
                .order_by('-timestamp')[:50]
            )
        else:
            context['member_activity_logs'] = []

        # Referral info
        from .models import MemberReferralReward
        context['referred_by'] = self.object.referred_by
        try:
            context['own_referral_reward'] = self.object.referral_reward
        except MemberReferralReward.DoesNotExist:
            context['own_referral_reward'] = None
        context['referrals_made'] = (
            Member.objects.filter(referred_by=self.object)
            .select_related('referral_reward')
            .order_by('-id')
        )
        from classes.models import ClassBooking
        context['group_bookings'] = list(
            ClassBooking.objects.filter(member=self.object)
            .select_related('group_class', 'group_class__instructor')
            .order_by('-group_class__session_date', '-group_class__start_time')[:50]
        )

        from .models import MembershipFreezeEvent, MembershipSettings
        context['membership_settings'] = MembershipSettings.load()
        context['freeze_events'] = list(
            MembershipFreezeEvent.objects.filter(member=self.object)
            .select_related('membership', 'payment')
            .order_by('-created_at')[:20]
        )

        from members.profile_sections import build_section_context
        # Outstanding rem for Collect dues on rail + Payments History (all sections).
        dues_total = (
            PaymentHistory.objects.filter(
                member=self.object,
                rem_amount__gt=0,
                refers_to__isnull=True,
            ).aggregate(t=Sum('rem_amount'))['t']
            or Decimal('0')
        )
        context['member_outstanding_dues'] = dues_total
        context.update(_member_reg_identity_context(self.request, self.object))
        context.update(build_section_context(self.request, self.object, self.profile_section, context))
        return context


def _member_reg_identity_context(request, member):
    from members.forms_reg_reissue import MemberRegReissueForm
    from members.models import MemberRegNoChangeLog
    from members.utils.reg_no_reassign import can_change_member_reg_no
    from members.utils.reg_no_series import REG_NO_SERIES_FORM_CHOICES, series_key_from_reg_no

    series_key = series_key_from_reg_no(member.reg_no or '')
    series_labels = dict(REG_NO_SERIES_FORM_CHOICES)
    ctx = {
        'member_reg_series_label': series_labels.get(series_key, series_key or '—'),
        'can_change_member_reg_no': can_change_member_reg_no(request.user),
        'reg_no_change_log': list(
            MemberRegNoChangeLog.objects.filter(member=member)
            .select_related('changed_by', 'payment')
            .order_by('-changed_at')[:20]
        ),
        'reg_reissue_form': MemberRegReissueForm(),
    }
    if not ctx['can_change_member_reg_no']:
        ctx['reg_reissue_form'] = None
    return ctx


@login_required
@require_POST
def member_reissue_reg_no(request, pk):
    from django.core.exceptions import ValidationError

    from members.forms_reg_reissue import MemberRegReissueForm
    from members.utils.reg_no_reassign import can_change_member_reg_no, reissue_member_reg_no

    if not can_change_member_reg_no(request.user):
        raise PermissionDenied('You do not have permission to change registration numbers.')

    member = get_object_or_404(Member.objects, pk=pk)
    form = MemberRegReissueForm(request.POST)
    referer = request.META.get('HTTP_REFERER') or reverse('members:member_detail', args=[pk])

    if not form.is_valid():
        messages.error(request, 'Could not reissue registration number. Check the form and try again.')
        return redirect(referer)

    try:
        new_reg = reissue_member_reg_no(
            member,
            target_series=form.cleaned_data['reg_no_series'],
            actor=request.user,
            source='profile',
            reason=form.cleaned_data.get('reason') or '',
            request=request,
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0] if getattr(exc, 'messages', None) else str(exc))
        return redirect(referer)

    messages.success(
        request,
        f'Registration number updated to {new_reg}. Door PIN (Client ID) is unchanged.',
    )
    return redirect(referer)


def _apply_member_email_verification(request, member, *, previous_email=None):
    """Set email_verified flags from OTP session / email change."""
    email = (member.email or '').strip()
    if not email:
        member.email_verified = False
        member.email_verified_at = None
        return
    prev = (previous_email or '').strip().lower()
    if prev and prev != email.lower():
        member.email_verified = False
        member.email_verified_at = None
    if member_email_otp_enabled() and session_email_is_verified(request, email):
        member.email_verified = True
        member.email_verified_at = timezone.now()
    elif not member_email_otp_enabled():
        # Soft checks only — do not claim OTP verification
        if prev and prev != email.lower():
            member.email_verified = False
            member.email_verified_at = None


class MemberUpdateView(LoginRequiredMixin, UpdateView):
    model = Member
    queryset = Member.objects.all()
    form_class = MemberForm
    template_name = 'members/member_form.html'
    login_url = '/accounts/login/'  # Redirect to custom login page
    
    def get_success_url(self):
        # Always redirect to member detail page after editing
        return reverse('members:member_detail', args=[self.object.pk])

    def dispatch(self, request, *args, **kwargs):
        if not (
            has_model_permission(request.user, 'Member', 'change')
            or has_model_permission(request.user, 'Member', 'edit_profile')
        ):
            raise PermissionDenied("You do not have permission to edit members.")
        from members.utils.gym_config import gym_config_allows
        if not gym_config_allows(request.user, 'allow_edit_member_profile'):
            raise PermissionDenied(
                "Editing member profiles is disabled by your gym configuration."
            )
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['request'] = self.request
        # For edit profile, we don't need membership-related kwargs
        # The form will handle personal information only
        return kwargs

    def get_context_data(self, **kwargs):
        from members.models import MemberDocument
        from members.profile_sections import (
            document_display_url,
            document_hint_text,
            document_type_labels,
            ensure_legacy_files_in_document_slots,
            member_document_map,
        )

        context = super().get_context_data(**kwargs)
        context['member_email_otp_enabled'] = member_email_otp_enabled()
        context['member_email_verified'] = bool(
            self.object and self.object.email and self.object.email_verified
        )
        if self.object:
            ensure_legacy_files_in_document_slots(self.object, self.request.user)
            docs = member_document_map(self.object)
            labels = document_type_labels()
            context['document_hint'] = document_hint_text()
            context['profile_documents'] = {
                'aadhaar': {
                    'label': labels.get(MemberDocument.TYPE_AADHAAR, 'Aadhar Card'),
                    'url': document_display_url(docs.get(MemberDocument.TYPE_AADHAAR)),
                    'doc': docs.get(MemberDocument.TYPE_AADHAAR),
                },
                'covid': {
                    'label': labels.get(MemberDocument.TYPE_COVID, 'Covid Vaccination'),
                    'url': document_display_url(docs.get(MemberDocument.TYPE_COVID)),
                    'doc': docs.get(MemberDocument.TYPE_COVID),
                },
            }
        return context

    def form_valid(self, form):
        # When updating a member, we keep the existing registration number

        # Capture pre-save values from DB before form.save(commit=False) mutates
        # self.object in-place (form.instance IS self.object in UpdateView).
        _pre = {}
        if self.object:
            try:
                _pre = Member.objects.filter(pk=self.object.pk).values(
                    'name', 'phone', 'email', 'dob', 'aadhaar_number', 'gender'
                ).get()
            except Exception:
                pass

        member = form.save(commit=False)

        # Registration numbers cannot be changed once assigned

        # Note: When editing, only personal information is updated
        # Membership data is handled through the separate edit_membership view

        # For edit mode, capture changes before saving
        if self.object:  # This is an edit, not a new member
            old_name = _pre.get('name', member.name)
            old_phone = _pre.get('phone', member.phone)
            old_email = _pre.get('email', member.email)
            old_dob = _pre.get('dob', member.dob)
            old_aadhaar = _pre.get('aadhaar_number', member.aadhaar_number)
            old_gender = _pre.get('gender', member.gender)

            _apply_member_email_verification(
                self.request, member, previous_email=old_email
            )
            
            # Save personal fields only — never persist photo via ModelForm
            member.save()
            from members.profile_sections import sync_uploaded_files_to_document_slots
            sync_uploaded_files_to_document_slots(
                member, form.cleaned_data, self.request.user
            )
            photo_result = _apply_member_photo_from_form(self.request, form, member)
            
            # Track what changed
            changes = []
            if old_name != member.name:
                changes.append(f"Name: {old_name} → {member.name}")
            if old_phone != member.phone:
                changes.append(f"Contact: {old_phone or 'Not provided'} → {member.phone or 'Not provided'}")
            if old_email != member.email:
                changes.append(f"Email: {old_email or 'Not provided'} → {member.email or 'Not provided'}")
            if old_gender != member.gender:
                old_g = dict(Member.GENDER_CHOICES).get(old_gender, old_gender or 'Not provided')
                new_g = dict(Member.GENDER_CHOICES).get(member.gender, member.gender or 'Not provided')
                changes.append(f"Gender: {old_g} → {new_g}")
            if old_dob != member.dob:
                old_dob_str = old_dob.strftime('%d-%m-%Y') if old_dob else 'Not provided'
                new_dob_str = member.dob.strftime('%d-%m-%Y') if member.dob else 'Not provided'
                changes.append(f"Date of Birth: {old_dob_str} → {new_dob_str}")
            if old_aadhaar != member.aadhaar_number:
                changes.append(
                    f"Aadhaar: {old_aadhaar or 'Not provided'} → {member.aadhaar_number or 'Not provided'}"
                )
            if photo_result == 'cleared':
                changes.append('Photo cleared')
            elif photo_result == 'updated':
                changes.append('Photo updated')
            elif photo_result == 'failed':
                changes.append('Photo update failed (Cloudinary)')

            # Keep reader verify-circle portrait in sync with Cloudinary photo.
            if photo_result in ('updated', 'cleared'):
                try:
                    from members.models import GymProfileSettings
                    from members.utils.device_access import clear_member_userpic, push_member_userpic
                    _gym = GymProfileSettings.load()
                    if _gym.allow_push_fingerprint and member.terminal_pin:
                        if photo_result == 'updated':
                            push_member_userpic(member)
                        else:
                            clear_member_userpic(member.terminal_pin)
                except Exception:
                    pass
            
            change_summary = ", ".join(changes) if changes else "Profile information updated"

            # Phone changed → update device PIN
            if old_phone != member.phone:
                try:
                    from members.models import DeviceCommandLog, DeviceUserMapping, GymProfileSettings
                    from members.utils.device_access import queue_device_command
                    from members.utils.phone import terminal_pin as _terminal_pin
                    _gym = GymProfileSettings.load()
                    if _gym.allow_push_fingerprint:
                        old_pin = None
                        try:
                            old_pin = _terminal_pin(old_phone) if old_phone else None
                        except (ValueError, Exception):
                            pass
                        if old_pin:
                            DeviceUserMapping.objects.filter(
                                member=member, device_user_id=old_pin
                            ).update(is_active=False)
                            # Must delete old PIN specifically — queue_device_command
                            # always uses current member.phone (new PIN), so build
                            # the delete command directly for the old PIN.
                            from members.utils.device_access import (
                                _delete_cmd_body,
                                _push_to_all_devices,
                                clear_pin_local_state,
                                device_commands_live,
                            )
                            clear_pin_local_state(old_pin)
                            _del_body = _delete_cmd_body(old_pin)
                            _live = device_commands_live()
                            _del_log = DeviceCommandLog.objects.create(
                                member=member,
                                action=DeviceCommandLog.ACTION_DELETE,
                                status=DeviceCommandLog.STATUS_QUEUED if _live else DeviceCommandLog.STATUS_DRY_RUN,
                                detail=f'auto: phone changed from {old_phone}',
                            )
                            if _live:
                                _push_to_all_devices(_del_body, _del_log)
                        new_pin = member.terminal_pin
                        if new_pin:
                            from members.utils.device_mapping import ensure_member_device_mapping
                            ensure_member_device_mapping(member)
                            queue_device_command(
                                member,
                                action=DeviceCommandLog.ACTION_ENROLL,
                                requested_by=self.request.user,
                                detail=f'auto: phone changed to {member.phone}',
                            )
                except Exception:
                    pass  # Never block profile save on device errors

            # Log activity
            log_activity(
                user=self.request.user,
                action='Member Profile Updated',
                description=f'Updated profile for {member.name} (Reg: {member.reg_no}): {change_summary}',
                request=self.request
            )

            messages.success(self.request, f"Member {member.name}'s profile updated successfully!")
            self.object = member
            return HttpResponseRedirect(self.get_success_url())
        
        # Save the member (personal information only)
        member.save()

        # Payments are never created/updated here — use Add Payment / Renew / Upgrade /
        # registration wizard. Legacy logic rewrote any GYM bill within 7 days and
        # orphaned payments without a membership period.
        
        # For new members only: Update corresponding MemberMembership record if dates or plan changed
        # Check if GP membership data is provided
        selected_program = form.cleaned_data.get('program_selection')
        plan = form.cleaned_data.get('membership_plan')
        start_date = form.cleaned_data.get('membership_start_date')
        end_date = form.cleaned_data.get('membership_end_date')
        
        # Only process membership creation for new members (not edits)
        if not self.object and selected_program == 'GP' and start_date and end_date:
            # Get the latest GP membership to update
            gym_membership = member.memberships.filter(
                membership_type='Gym', 
                program_type='GP'
            ).order_by('-start_date', '-end_date').first()
            
            if gym_membership:
                # Update existing gym membership record with overlap validation
                # Validation already done in form.clean(), but double-check here
                from .models import MemberMembership as MM
                is_valid, error_message = MM.validate_membership_overlap(
                    member=member,
                    membership_type='Gym',
                    program_type='GP',
                    start_date=start_date,
                    end_date=end_date,
                    exclude_period_id=gym_membership.pk
                )
                if not is_valid:
                    messages.error(self.request, error_message)
                    return super().form_invalid(form)
                
                gym_membership.plan = plan or gym_membership.plan
                gym_membership.start_date = start_date
                gym_membership.end_date = end_date
                gym_membership.save()
                messages.success(self.request, f"Member {member.name}'s GP membership dates updated successfully!")
            else:
                # Create new gym membership record if none exists
                # Validation already done in form.clean()
                MemberMembership.objects.create(
                    member=member,
                    membership_type='Gym',
                    program_type='GP',
                    plan=plan or 'Monthly',
                    start_date=start_date,
                    end_date=end_date
                )
                messages.success(self.request, f"GP membership created for {member.name}!")
        
        # For new members only: Handle PP membership logic
        if not self.object:
            pp_membership = member.memberships.filter(membership_type='Personal Programme').first()
            has_pp = bool(pp_membership)
            add_pp = form.cleaned_data.get('add_pp')
            renew_pp = form.cleaned_data.get('renew_pp')
            pp_plan = form.cleaned_data.get('pp_plan')
            pp_start_date = form.cleaned_data.get('pp_start_date')
            pp_end_date = form.cleaned_data.get('pp_end_date')
            pp_amount = form.cleaned_data.get('pp_amount')
            pp_rem_amount = form.cleaned_data.get('pp_rem_amount') if form.cleaned_data.get('pp_rem_amount') not in [None, ''] else 0
            
            # Handle PP creation for new members
            if (selected_program == 'PP' or add_pp) and pp_plan and pp_start_date and pp_end_date:
                # Create new PP membership
                # Validation already done in form.clean()
                MemberMembership.objects.create(
                    member=member,
                    membership_type='Personal Programme',
                    plan=pp_plan,
                    program_type='PP',
                    start_date=pp_start_date,
                    end_date=pp_end_date
                )
                # Create PP payment if provided, using the PP start date
                if pp_amount not in [None, '']:
                    PaymentHistory.objects.create(
                        member=member,
                        payment_date=pp_start_date,
                        amount=pp_amount,
                        rem_amount=pp_rem_amount,
                        payment_type='PP',
                        notes='PP payment on creation',
                        created_by=self.request.user,
                    )
                messages.success(self.request, f"Personal Programme membership added for {member.name}!")
                
        # Add general success message if not already added
        if not messages.get_messages(self.request):
            messages.success(self.request, f"Member {member.name}'s details updated successfully!")
                    
        return super().form_valid(form)

class MemberDeleteView(LoginRequiredMixin, DeleteView):
    model = Member
    queryset = Member.objects.all()
    template_name = 'members/member_confirm_delete.html'
    context_object_name = 'member'
    success_url = reverse_lazy('members:member_list')
    login_url = '/admin/login/'  # Redirect to admin login page

    def dispatch(self, request, *args, **kwargs):
        if not has_model_permission(request.user, 'Member', 'delete'):
            raise PermissionDenied("You do not have permission to delete members.")
        return super().dispatch(request, *args, **kwargs)

    # Reader purge runs in members.signals.purge_member_readers_on_delete (pre_delete).
    # Do not put it on view.delete() — Django 5 DeleteView never calls that method.

def _build_dashboard_metrics(today):
    """Heavy dashboard aggregates — cached briefly to cut Mumbai SQL RTTs on repeat views."""
    from types import SimpleNamespace
    from .models import BackupEvent

    seven_days_later = today + timedelta(days=7)
    seven_days_ago = today - timedelta(days=7)
    thirty_days_later = today + timedelta(days=30)
    thirty_days_ago = today - timedelta(days=30)
    six_months_ago = today - timedelta(days=180)
    twelve_months_ago = today - timedelta(days=365)

    total_members = Member.objects.count()
    total_members_with_any_membership = MemberMembership.objects.values('member_id').distinct().count()
    total_renewals_count = MemberMembership.objects.count() - total_members_with_any_membership

    active_members_count = Member.objects.filter(
        memberships__start_date__lte=today,
        memberships__end_date__gte=today,
    ).distinct().count()

    avg_renewals_per_member = (
        total_renewals_count / total_members if total_members > 0 else 0
    )

    expiring_soon_members_list = list(
        Member.objects.filter(
            memberships__end_date__gte=today,
            memberships__end_date__lte=seven_days_later,
        )
        .annotate(
            actual_expiry_date=Min(
                'memberships__end_date',
                filter=Q(memberships__end_date__gte=today)
                & Q(memberships__end_date__lte=seven_days_later),
            )
        )
        .distinct()
        .order_by('actual_expiry_date')[:10]
    )

    recently_added_members_list = list(
        Member.objects.filter(
            memberships__start_date__gte=seven_days_ago,
            memberships__start_date__lte=today,
        )
        .order_by('-memberships__start_date')
        .distinct()[:10]
    )

    monthly_payment_activity = list(
        PaymentHistory.objects.filter(payment_date__gte=six_months_ago)
        .annotate(month=TruncMonth('payment_date'))
        .values('month')
        .annotate(count=Count('id'))
        .order_by('month')
    )

    recent_payments_list = list(
        PaymentHistory.objects.select_related('member').order_by('-payment_date')[:5]
    )

    renewal_distribution_data = list(
        MemberMembership.objects.values('member_id')
        .annotate(periods=Count('id'))
        .annotate(renewals=F('periods') - Value(1))
        .values('renewals')
        .filter(renewals__gte=1)
        .annotate(total=Count('member_id'))
        .order_by('renewals')
    )

    prior_membership_qs = MemberMembership.objects.filter(
        member=OuterRef('member_id'),
        start_date__lt=OuterRef('start_date'),
    ).exclude(pk=OuterRef('pk'))

    recent_renewals_list = list(
        MemberMembership.objects.select_related('member')
        .filter(start_date__gte=thirty_days_ago)
        .annotate(has_prior=Exists(prior_membership_qs))
        .filter(has_prior=True)
        .order_by('-start_date')[:10]
    )

    latest_backup = BackupEvent.objects.order_by('-sent_at').first()
    backup_settings_obj = (
        SimpleNamespace(last_backup_sent=latest_backup.sent_at) if latest_backup else None
    )

    members_joined_monthly_data = list(
        MemberMembership.objects.filter(
            membership_type='Gym',
            start_date__gte=six_months_ago,
        )
        .annotate(month=TruncMonth('start_date'))
        .values('month')
        .annotate(count=Count('id'))
        .order_by('month')
    )

    revenue_monthly = list(
        PaymentHistory.objects.filter(payment_date__gte=twelve_months_ago)
        .annotate(month=TruncMonth('payment_date'))
        .values('month')
        .annotate(
            total_amount=Coalesce(
                Sum('amount'),
                Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)),
            )
        )
        .order_by('month')
    )

    return {
        'total_members': total_members,
        'total_renewals': total_renewals_count,
        'avg_renewals': f'{avg_renewals_per_member:.2f}',
        'expiring_soon_members': expiring_soon_members_list,
        'recently_added_members': recently_added_members_list,
        'monthly_payments': monthly_payment_activity,
        'recent_payments': recent_payments_list,
        'renewal_distribution': renewal_distribution_data,
        'recent_renewals': recent_renewals_list,
        'backup_settings': backup_settings_obj,
        'active_members_count': active_members_count,
        'expiring_soon_count': Member.objects.filter(
            memberships__end_date__gte=today,
            memberships__end_date__lte=thirty_days_later,
        )
        .distinct()
        .count(),
        'pending_payments_count': Member.objects.filter(payments__rem_amount__gt=0)
        .distinct()
        .count(),
        'total_revenue': (PaymentHistory.objects.aggregate(total=Sum('amount'))['total'] or 0),
        'today': today,
        'members_joined_monthly_data': json.dumps(members_joined_monthly_data, default=str),
        'revenue_monthly_data': json.dumps(revenue_monthly, default=str),
        'revenue_monthly': revenue_monthly,
    }


def _today_punch_feed(today, link_staff=True):
    """Live biometric feed — not cached so check-ins show immediately."""
    from .models import PunchLog
    from members.utils.punch_display import enrich_punches_for_display
    from members.utils.punch_ingest import verify_label

    today_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    today_punches = list(
        PunchLog.objects.filter(punched_at__gte=today_start)
        .select_related('member')
        .order_by('-punched_at')[:40]
    )
    for punch in today_punches:
        punch.verify_label = verify_label(punch.verify_type)
    enrich_punches_for_display(today_punches, link_staff=link_staff)
    return {
        'today_punches': today_punches,
        'today_checkin_count': (
            PunchLog.objects.filter(punched_at__gte=today_start, member__isnull=False)
            .values('member_id')
            .distinct()
            .count()
        ),
        'unmapped_punch_count': PunchLog.objects.filter(member__isnull=True).count(),
    }


def _parse_dashboard_date_range(request, today):
    """GET from/to (YYYY-MM-DD); default both to today. Clamp inverted ranges."""
    raw_from = (request.GET.get('from') or '').strip()
    raw_to = (request.GET.get('to') or '').strip()
    range_from = today
    range_to = today
    try:
        if raw_from:
            range_from = date.fromisoformat(raw_from)
    except ValueError:
        range_from = today
    try:
        if raw_to:
            range_to = date.fromisoformat(raw_to)
    except ValueError:
        range_to = today
    if range_from > range_to:
        range_from, range_to = range_to, range_from
    return range_from, range_to


def _build_dashboard_ops_overview(today, range_from, range_to, present_count):
    """GymOwl dashboard parity KPIs for the selected date range + today events."""
    from crm.models import Lead, LeadFollowUp, LeadSource

    active_count = (
        Member.objects.filter(
            memberships__start_date__lte=today,
            memberships__end_date__gte=today,
            memberships__status=MemberMembership.STATUS_ACTIVE,
        )
        .distinct()
        .count()
    )
    upcoming_count = (
        Member.objects.filter(memberships__start_date__gt=today).distinct().count()
    )
    inactive_count = max(
        Member.objects.count() - active_count - upcoming_count,
        0,
    )
    absent_count = max(active_count - present_count, 0)

    birthday_count = Member.objects.filter(
        dob__isnull=False,
        dob__day=today.day,
        dob__month=today.month,
    ).count()
    # No anniversary field in SHG — surface 0 for GymOwl card parity
    anniversary_count = 0

    new_leads_count = Lead.objects.filter(
        created_at__date__gte=range_from,
        created_at__date__lte=range_to,
    ).count()
    enquiry_sales_count = Lead.objects.filter(
        converted_at__date__gte=range_from,
        converted_at__date__lte=range_to,
        converted_to_member__isnull=False,
    ).count()

    fu_open = LeadFollowUp.objects.filter(completed=False)
    fu_done_in_range = LeadFollowUp.objects.filter(
        completed=True,
        completed_at__date__gte=range_from,
        completed_at__date__lte=range_to,
    ).count()
    fu_total_open = fu_open.count()

    payments_in_range = PaymentHistory.objects.filter(
        payment_date__gte=range_from,
        payment_date__lte=range_to,
        refers_to__isnull=True,
    )
    prior_membership_qs = MemberMembership.objects.filter(
        member=OuterRef('member_id'),
        start_date__lt=OuterRef('period__start_date'),
    ).exclude(pk=OuterRef('period_id'))
    # Fresh/renewal KPIs exclude lifecycle-tagged payments (freeze/upgrade/resale)
    payments_for_fresh_renewal = payments_in_range.exclude(
        payment_type__in=['FREEZE', 'UPGRADE', 'RESALE']
    )
    payments_classified = payments_for_fresh_renewal.annotate(
        has_prior=Exists(prior_membership_qs)
    )
    fresh_qs = payments_classified.filter(Q(period__isnull=True) | Q(has_prior=False))
    renewal_qs = payments_classified.filter(period__isnull=False, has_prior=True)
    pp_qs = payments_in_range.filter(Q(payment_type='PP') | Q(period__program_type='PP'))
    pp_fresh_qs = payments_classified.filter(
        Q(payment_type='PP') | Q(period__program_type='PP')
    ).filter(Q(period__isnull=True) | Q(has_prior=False))
    pp_renewal_qs = payments_classified.filter(
        Q(payment_type='PP') | Q(period__program_type='PP'),
        period__isnull=False,
        has_prior=True,
    )
    # Transformation = packages/plans mentioning transform (none → 0)
    transform_q = (
        Q(period__package__name__icontains='transform')
        | Q(period__plan__icontains='transform')
        | Q(notes__icontains='transform')
    )
    transform_fresh_qs = fresh_qs.filter(transform_q)
    transform_renewal_qs = renewal_qs.filter(transform_q)

    def _agg(qs):
        row = qs.aggregate(
            total=Coalesce(
                Sum('amount'),
                Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)),
            ),
            count=Count('id'),
        )
        return row['total'] or 0, row['count'] or 0

    sales_total_amt, sales_total_n = _agg(payments_in_range)
    fresh_amt, fresh_n = _agg(fresh_qs)
    renewal_amt, renewal_n = _agg(renewal_qs)
    pp_amt, pp_n = _agg(pp_qs)
    pp_fresh_amt, pp_fresh_n = _agg(pp_fresh_qs)
    pp_renewal_amt, pp_renewal_n = _agg(pp_renewal_qs)
    xf_fresh_amt, xf_fresh_n = _agg(transform_fresh_qs)
    xf_renewal_amt, xf_renewal_n = _agg(transform_renewal_qs)

    balance_due_amt = (
        Member.objects.filter(payments__rem_amount__gt=0)
        .distinct()
        .aggregate(
            total=Coalesce(
                Sum('payments__rem_amount', filter=Q(payments__rem_amount__gt=0)),
                Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)),
            )
        )['total']
        or 0
    )
    balance_paid_amt, balance_paid_n = _agg(
        payments_in_range.filter(Q(rem_amount__lte=0) | Q(rem_amount__isnull=True), amount__gt=0)
    )

    transfers_n = MemberMembership.objects.filter(
        transferred_at__date__gte=range_from,
        transferred_at__date__lte=range_to,
        transferred_to__isnull=False,
    ).count()
    upgrades_n = payments_in_range.filter(payment_type='UPGRADE').count()
    resales_n = payments_in_range.filter(payment_type='RESALE').count()

    # Live ≈ members with a punch in the last 3 hours (no check-out device signal)
    from .models import PunchLog
    live_since = timezone.now() - timedelta(hours=3)
    live_count = (
        PunchLog.objects.filter(punched_at__gte=live_since, member__isnull=False)
        .values('member_id')
        .distinct()
        .count()
    )

    lead_types = list(
        Lead.objects.filter(created_at__date__gte=range_from, created_at__date__lte=range_to)
        .values('source__name')
        .annotate(count=Count('id'))
        .order_by('-count')
    )
    if not lead_types:
        lead_types = list(
            LeadSource.objects.filter(is_active=True)
            .annotate(count=Count('leads'))
            .values('name', 'count')
            .order_by('-count')[:8]
        )
        for row in lead_types:
            row['source__name'] = row.pop('name', 'Unknown')

    return {
        'range_from': range_from,
        'range_to': range_to,
        'overview_active_count': active_count,
        'overview_upcoming_count': upcoming_count,
        'overview_inactive_count': inactive_count,
        'overview_present_count': present_count,
        'overview_absent_count': absent_count,
        'overview_birthday_count': birthday_count,
        'overview_anniversary_count': anniversary_count,
        'overview_new_leads_count': new_leads_count,
        'overview_enquiry_sales_count': enquiry_sales_count,
        'overview_fu_total': fu_total_open,
        'overview_fu_done': fu_done_in_range,
        'sales_total_amt': sales_total_amt,
        'sales_total_n': sales_total_n,
        'sales_fresh_amt': fresh_amt,
        'sales_fresh_n': fresh_n,
        'sales_renewal_amt': renewal_amt,
        'sales_renewal_n': renewal_n,
        'sales_pp_amt': pp_amt,
        'sales_pp_n': pp_n,
        'sales_pp_fresh_amt': pp_fresh_amt,
        'sales_pp_fresh_n': pp_fresh_n,
        'sales_pp_renewal_amt': pp_renewal_amt,
        'sales_pp_renewal_n': pp_renewal_n,
        'sales_xf_fresh_amt': xf_fresh_amt,
        'sales_xf_fresh_n': xf_fresh_n,
        'sales_xf_renewal_amt': xf_renewal_amt,
        'sales_xf_renewal_n': xf_renewal_n,
        'sales_balance_due_amt': balance_due_amt,
        'sales_balance_paid_amt': balance_paid_amt,
        'sales_balance_paid_n': balance_paid_n,
        'sales_transfers_n': transfers_n,
        'sales_upgrades_n': upgrades_n,
        'sales_resales_n': resales_n,
        'live_members_count': live_count,
        'lead_types_chart': lead_types,
        'lead_types_total': sum(r.get('count') or 0 for r in lead_types),
    }


def _dashboard_permissions(user) -> dict:
    """Which dashboard sections this user may see (Access Control view rights)."""
    perms = {
        'dash_can_leads': has_model_permission(user, 'Lead', 'view'),
        'dash_can_members': has_model_permission(user, 'Member', 'view'),
        'dash_can_payments': has_model_permission(user, 'PaymentHistory', 'view'),
        'dash_can_attendance': has_model_permission(user, 'AttendanceRecord', 'view'),
    }
    perms['dash_can_follow_ups'] = (
        perms['dash_can_leads'] or perms['dash_can_members'] or perms['dash_can_payments']
    )
    perms['dash_has_any'] = any(perms.values())
    return perms


def _dashboard_follow_up_rows(request, today, range_from=None, range_to=None):
    """GymOwl Follow Ups block — shared unified queue builder, scoped to dashboard dates."""
    from django.core.paginator import Paginator
    from crm.services.followup_queue import build_followup_rows

    fu_type = (request.GET.get('fu_type') or 'all').strip().lower()
    hide = request.GET.get('fu_hide') == '1'
    per_page = request.GET.get('fu_per_page') or '5'
    try:
        per_page = max(5, min(int(per_page), 50))
    except ValueError:
        per_page = 5

    if range_from is None or range_to is None:
        range_from, range_to = today, today

    rows = []
    if not hide:
        built = build_followup_rows(
            user=request.user,
            today=today,
            follow_type='' if fu_type in ('all', '') else fu_type,
            date_from=range_from,
            date_to=range_to,
            dismissed_renewal=set(request.session.get('dash_renewal_fu_done') or []),
            dismissed_birthday=set(request.session.get('fu_birthday_done') or []),
            dismissed_expired=set(request.session.get('fu_expired_done') or []),
            dismissed_balance_due=set(request.session.get('fu_balance_due_done') or []),
        )
        perms = _dashboard_permissions(request.user)
        kind_allowed = {
            'crm': perms['dash_can_leads'],
            'balance_due': perms['dash_can_payments'],
        }
        for r in built:
            if not kind_allowed.get(r['kind'], perms['dash_can_members']):
                continue
            rows.append({
                'kind': r['kind'],
                'pk': r['pk'],
                'name': r['name'],
                'phone': r['phone'],
                'follow_up_type': r['follow_up_type'],
                'when': r['when'],
                'status': r.get('convertibility_display') or r.get('status_label') or '',
                'score': r.get('score'),
                'comment': r.get('comment') or '',
                'lead_id': r.get('lead_pk'),
                'member_id': r.get('member_id'),
                'amount_due': r.get('amount_due'),
            })

    page = Paginator(rows, per_page).get_page(request.GET.get('fu_page'))
    return {
        'fu_hide': hide,
        'fu_type': fu_type,
        'fu_per_page': per_page,
        'fu_page_obj': page,
        'fu_rows': page,
        'fu_heading_count': len(rows) if not hide else 0,
    }


@login_required
@require_POST
def dashboard_renewal_followup_done(request, member_id):
    """GymOwl Follow Ups → Done for membership-renewal rows (session dismiss)."""
    get_object_or_404(Member.objects, pk=member_id)
    done = list(request.session.get('dash_renewal_fu_done') or [])
    if member_id not in done:
        done.append(member_id)
        request.session['dash_renewal_fu_done'] = done
        request.session.modified = True
    messages.success(request, 'Renewal follow-up marked as done.')
    next_url = (request.POST.get('next') or '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('dashboard')


# Dashboard View
@login_required
def dashboard(request):
    from django.core.cache import cache

    today = timezone.now().date()
    range_from, range_to = _parse_dashboard_date_range(request, today)

    cache_key = f'dashboard_metrics:{today.isoformat()}'
    metrics = cache.get(cache_key)
    if metrics is None:
        metrics = _build_dashboard_metrics(today)
        cache.set(cache_key, metrics, 90)

    from members.staff_views import _can_manage_employees

    punch_feed = _today_punch_feed(today, link_staff=_can_manage_employees(request.user))
    ops_key = (
        f'dashboard_ops_v2:{today.isoformat()}:'
        f'{range_from.isoformat()}:{range_to.isoformat()}:'
        f'{punch_feed["today_checkin_count"]}'
    )
    ops = cache.get(ops_key)
    if ops is None:
        ops = _build_dashboard_ops_overview(
            today, range_from, range_to, punch_feed['today_checkin_count']
        )
        cache.set(ops_key, ops, 45)

    search_q = (request.GET.get('q') or request.GET.get('search') or '').strip()

    context = {
        **metrics,
        **punch_feed,
        **ops,
        **_dashboard_follow_up_rows(request, today, range_from, range_to),
        **_dashboard_permissions(request.user),
        'is_admin': request.user.is_superuser,
        'is_staff': request.user.is_staff and not request.user.is_superuser,
        'member_search_q': search_q,
    }
    return render(request, 'members/dashboard.html', context)


def _member_live_search_dest_url(member, dest):
    """Resolve typeahead click target for shared live search."""
    dest = (dest or 'profile').strip().lower()
    if dest in ('workout', 'plan', 'plans'):
        return reverse('members:member_plan_generate', args=[member.pk])
    if dest in ('diet', 'diets'):
        return reverse('members:member_diet_generate', args=[member.pk])
    return reverse('members:member_detail', args=[member.pk])


@login_required
@require_http_methods(['GET'])
def member_live_search(request):
    """JSON typeahead for member search fields — name, phone, reg, email."""
    from .filters import filter_member_search

    if not has_model_permission(request.user, 'Member', 'view'):
        return JsonResponse({'error': 'forbidden'}, status=403)

    q = (request.GET.get('q') or request.GET.get('search') or '').strip()
    if len(q) < 2:
        return JsonResponse({'results': [], 'q': q})

    limit = 10
    try:
        limit = min(max(int(request.GET.get('limit') or 10), 1), 20)
    except (TypeError, ValueError):
        limit = 10

    dest = (request.GET.get('dest') or 'profile').strip().lower()

    qs = filter_member_search(Member.objects.all(), 'search', q)
    qs = qs.prefetch_related(
        Prefetch(
            'memberships',
            queryset=MemberMembership.objects.select_related('package').order_by(
                '-end_date', '-id'
            ),
        )
    ).order_by('name')[:limit]

    results = []
    for member in qs:
        membership = member.memberships.all()[0] if member.memberships.all() else None
        status = ''
        end_date = None
        package = ''
        if membership is not None:
            try:
                status = membership.get_status() or ''
            except Exception:
                status = membership.status or ''
            end_date = membership.end_date.isoformat() if membership.end_date else None
            package = (membership.package.name if getattr(membership, 'package_id', None) else '') or (
                membership.plan or ''
            )
        results.append({
            'id': member.pk,
            'name': member.name or '',
            'reg_no': member.reg_no or '',
            'phone': member.phone or '',
            'email': member.email or '',
            'status': status,
            'end_date': end_date,
            'package': package,
            'url': _member_live_search_dest_url(member, dest),
        })

    return JsonResponse({'results': results, 'q': q, 'dest': dest})


# New View for Single Reminder
@login_required
def send_single_reminder(request, pk):
    from members.utils.mail import client_email_ready

    if not (
        has_model_permission(request.user, 'Member', 'change')
        or has_model_permission(request.user, 'Member', 'view')
    ):
        raise PermissionDenied("You do not have permission to send member reminders.")

    member = get_object_or_404(Member.objects, pk=pk)
    recipient_email = (member.email or '').strip()

    if not recipient_email or '@' not in recipient_email:
        messages.error(request, f"Cannot send reminder: Member '{member.name}' has invalid contact info ('{recipient_email}').")
        return redirect('members:member_list')

    from members.utils.notify_gates import member_email_allowed, owner_email_allowed

    if not member_email_allowed('expiry'):
        messages.warning(
            request,
            'Membership due emails could not be sent.',
        )
        referer_url = request.META.get('HTTP_REFERER', reverse_lazy('members:member_list'))
        return redirect(referer_url)

    if not client_email_ready():
        messages.error(
            request,
            "Cannot send reminder: client email is not configured. "
            "On web set RESEND_API_KEY; on desk set CLIENT_EMAIL_* in .env."
        )
        referer_url = request.META.get('HTTP_REFERER', reverse_lazy('members:member_list'))
        return redirect(referer_url)

    try:
        # --- Part 1: Professional due email to member (no gym Gmail CC) ---
        from members.utils.member_email import send_member_notify_email
        from members.utils.member_sms import KIND_DUE, context_from_sale

        latest = (
            member.memberships.exclude(status='TRANSFERRED')
            .order_by('-end_date', '-pk')
            .select_related('package')
            .first()
        )
        ctx = context_from_sale(member, membership=latest)
        if latest and latest.end_date:
            ctx['DUE_DATE'] = latest.end_date.strftime('%d-%m-%Y')
        if not send_member_notify_email(
            member,
            KIND_DUE,
            context=ctx,
            membership=latest,
        ):
            raise RuntimeError('member due email not sent')
        messages.success(request, f"Member reminder sent successfully to {member.name} ({recipient_email}) via gym email.")

        # --- Part 2: Owner alert is Email Report only (gated by owner_email_allowed) ---
        if owner_email_allowed('expiry'):
            from members.utils.member_notify import _record_notify

            admin_subject = f"Manual Reminder Sent: {member.name}"
            latest_gp = member.memberships.filter(membership_type='Gym').order_by('-end_date').first()
            latest_end = latest_gp.end_date if latest_gp else None
            admin_message = (
                f"An expiry reminder was manually sent to {member.name} ({recipient_email}) "
                f"by user {request.user.username}. Member expires on: {latest_end}."
            )
            _record_notify(
                member=member,
                channel='owner_email',
                kind='due',
                status='sent',
                recipient='',
                subject=admin_subject,
                detail=admin_message,
            )
            messages.info(request, 'Owner copy recorded on Email Report.')

    except Exception:
        messages.error(
            request,
            f'Could not send the reminder to {member.name}. Please check the email settings and try again.',
        )

    # Redirect back to the referring page or member list
    referer_url = request.META.get('HTTP_REFERER', reverse_lazy('members:member_list'))
    return redirect(referer_url)


def _whatsapp_staff_allowed(user) -> bool:
    return (
        has_model_permission(user, 'Member', 'change')
        or has_model_permission(user, 'Member', 'view')
    )


@login_required
@require_POST
def send_whatsapp_reminder(request, pk):
    """Send membership reminder via Cloud API (desk) when configured."""
    from members.utils.whatsapp import send_membership_reminder, whatsapp_api_ready

    if not _whatsapp_staff_allowed(request.user):
        raise PermissionDenied('You do not have permission to send WhatsApp reminders.')

    member = get_object_or_404(Member.objects, pk=pk)
    referer = request.META.get('HTTP_REFERER') or reverse('members:member_detail', args=[pk])

    if not whatsapp_api_ready():
        messages.error(
            request,
            'WhatsApp API is not ready. Set WHATSAPP_ACCESS_TOKEN in .env '
            '(or use the click-to-chat WhatsApp button when API is off).',
        )
        return redirect(referer)

    membership = None
    membership_pk = request.POST.get('membership_pk') or request.GET.get('membership_pk')
    if membership_pk:
        membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)

    result = send_membership_reminder(member, membership=membership)
    if result.ok:
        messages.success(request, f'WhatsApp reminder sent to {member.name}.')
        try:
            log_activity(
                user=request.user,
                action='WhatsApp Reminder',
                description=f'Sent WhatsApp membership reminder to {member.name} ({member.phone})',
                request=request,
            )
        except Exception:
            pass
    else:
        from members.utils.client_messages import client_safe_error, looks_technical
        wa_msg = result.message or ''
        messages.error(
            request,
            wa_msg if wa_msg and not looks_technical(wa_msg) else client_safe_error(
                None, action='send the WhatsApp reminder'
            ),
        )
    return redirect(referer)


@login_required
@require_POST
def send_whatsapp_birthday(request, pk):
    """Send birthday wish via Cloud API (desk) when configured."""
    from members.utils.whatsapp import send_birthday_wish, whatsapp_api_ready

    if not _whatsapp_staff_allowed(request.user):
        raise PermissionDenied('You do not have permission to send WhatsApp messages.')

    member = get_object_or_404(Member.objects, pk=pk)
    referer = request.META.get('HTTP_REFERER') or reverse('members:member_list')

    if not whatsapp_api_ready():
        messages.error(
            request,
            'WhatsApp API is not ready. Set WHATSAPP_ACCESS_TOKEN in .env.',
        )
        return redirect(referer)

    result = send_birthday_wish(member)
    if result.ok:
        messages.success(request, f'Birthday WhatsApp sent to {member.name}.')
        try:
            log_activity(
                user=request.user,
                action='WhatsApp Birthday',
                description=f'Sent WhatsApp birthday wish to {member.name} ({member.phone})',
                request=request,
            )
        except Exception:
            pass
    else:
        from members.utils.client_messages import client_safe_error, looks_technical
        wa_msg = result.message or ''
        messages.error(
            request,
            wa_msg if wa_msg and not looks_technical(wa_msg) else client_safe_error(
                None, action='send the birthday WhatsApp'
            ),
        )
    return redirect(referer)


# View to manually trigger backup email
@login_required
def trigger_email_backup(request):
    from members.utils.owner_export import is_gym_owner_exporter

    if not is_gym_owner_exporter(request.user):
        raise PermissionDenied("Only gym owners can trigger Excel backups.")
    if request.method == 'POST': # Ensure it's triggered by a POST, e.g., from a form/button
        success, message = members_utils.email_excel_backup()  # Now actually calls the backup function
        if success:
            # Record manual backup event only
            BackupEvent.objects.create(initiated_by=getattr(request.user, 'username', 'unknown'))
            messages.success(request, f"Manual backup email initiated successfully: {message}")
        else:
            messages.error(request, f"Manual backup email failed: {message}")
        return redirect('members:dashboard') # Redirect back to dashboard
    else:
        # If accessed via GET, just redirect back (or show an error/confirmation page)
        return redirect('members:dashboard')

# Landing Page View
@login_required
def landing_page(request):
    # This view simply renders the landing page template
    return render(request, 'landing_page.html')

def _payments_home_url(member_pk):
    return reverse(
        'members:member_profile_section',
        kwargs={'pk': member_pk, 'section': 'payments'},
    )


def _wants_payment_panel(request):
    return request.POST.get('panel') == '1' or request.GET.get('panel') == '1'


def _safe_member_payments_next(request, member_pk):
    """Only this member's Payment History URL. Anything else is ignored."""
    from urllib.parse import urlparse

    expected = _payments_home_url(member_pk)
    candidate = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if not candidate:
        return expected
    parsed = urlparse(candidate)
    if parsed.scheme or parsed.netloc or not (parsed.path or '').startswith('/'):
        return expected
    if parsed.path.rstrip('/') != expected.rstrip('/'):
        return expected
    return expected


def _payment_action_done(request, member_pk):
    url = _safe_member_payments_next(request, member_pk)
    if _wants_payment_panel(request):
        return JsonResponse({'ok': True, 'redirect': url})
    return redirect(url)


def _payment_panel_context(request, member_pk, extra):
    extra['payments_next'] = _payments_home_url(member_pk)
    extra['panel'] = _wants_payment_panel(request)
    return extra


def _payment_sale_context(request):
    """Sale-sheet catalog and payment permissions for add/edit payment."""
    from members.registration_views import _mode_extras_json, _sale_sheet_catalog
    ctx = _sale_sheet_catalog()
    ctx['mode_extras_json'] = _mode_extras_json()
    ctx['can_apply_discount'] = has_model_permission(request.user, 'PaymentHistory', 'discount')
    ctx['can_split'] = has_model_permission(request.user, 'PaymentHistory', 'split_payment')
    return ctx


def _strip_payment_discount(request, cleaned, form=None):
    """Drop coupon/manual discount when the user lacks PaymentHistory.discount."""
    if has_model_permission(request.user, 'PaymentHistory', 'discount'):
        return
    from members.utils.coupons import revert_coupon_on_cleaned

    originals = getattr(form, '_coupon_originals', None) if form is not None else None
    revert_coupon_on_cleaned(cleaned, originals)
    if form is not None:
        form._resolved_coupon = None
        form._coupon_discount = None
        form._coupon_originals = None


def _apply_cleaned_money_fields(payment, cleaned):
    """
    Copy payable fields from cleaned_data onto the payment instance.

    ModelForm._post_clean already wrote values during is_valid(); after a
    permission strip we must re-sync so save() does not keep the discounted amount.
    """
    if 'amount' in cleaned:
        payment.amount = cleaned.get('amount')
    if 'rem_amount' in cleaned:
        rem = cleaned.get('rem_amount')
        payment.rem_amount = 0 if rem in (None, '') else rem
    if 'discount_amount' in cleaned:
        payment.discount_amount = cleaned.get('discount_amount')
    if 'coupon_code' in cleaned:
        payment.coupon_code = cleaned.get('coupon_code') or ''
        if not payment.coupon_code:
            payment.coupon = None


def _payment_seed(payment):
    """Bill/paid seeds for the shared sale calculator (same maths as renew/add sale)."""
    from decimal import Decimal
    if payment is None or not getattr(payment, 'pk', None):
        return {
            'seed_bill': '',
            'seed_paid': '',
            'seed_method': 'OTHER',
            'seed_surcharge': '0',
            'seed_discount': '0',
        }
    paid = Decimal(str(payment.amount or 0))
    rem = Decimal(str(payment.rem_amount or 0))
    disc = Decimal(str(payment.discount_amount or 0))
    sur = Decimal(str(payment.surcharge_amount or 0))
    bill = paid + rem + disc - sur
    if bill < 0:
        bill = Decimal('0')
    return {
        'seed_bill': f'{bill:.2f}',
        'seed_paid': f'{paid:.2f}',
        'seed_method': payment.payment_method or 'OTHER',
        'seed_surcharge': f'{sur:.2f}',
        'seed_discount': f'{disc:.2f}',
    }


@login_required
def edit_payment(request, pk, payment_pk):
    if not has_model_permission(request.user, 'PaymentHistory', 'change'):
        raise PermissionDenied("You do not have permission to edit payments.")
    payment = get_object_or_404(PaymentHistory.objects, pk=payment_pk, member_id=pk)
    
    if request.method == 'POST':
        form = PaymentHistoryForm(request.POST, instance=payment, member=payment.member, is_adding=False, user=request.user)
        if form.is_valid():
            try:
                # Capture before data for activity log
                before_amount = payment.amount
                before_date = payment.payment_date
                before_method = payment.payment_method
                before_type = payment.payment_type
                
                # Always update this payment row — never merge/delete by same date
                # (same-day sale + upgrade is normal; merge wiped invoice lines / bill nos).
                if payment.refers_to:
                    form.save()
                    payment.refresh_from_db()
                    log_activity(
                        user=request.user,
                        action='Refund Updated',
                        description=f'Updated refund of ₹{before_amount} → ₹{payment.amount} for {payment.member.name} (Original payment: {payment.refers_to.payment_date.strftime("%d-%m-%Y")})',
                        request=request
                    )
                    messages.success(request, "Refund record updated successfully")
                else:
                    _strip_payment_discount(request, form.cleaned_data, form=form)
                    form.save()
                    payment.refresh_from_db()

                    if has_model_permission(request.user, 'PaymentHistory', 'split_payment'):
                        from members.utils.payment_splits import parse_splits, save_splits, SplitValidationError
                        try:
                            splits = parse_splits(request.POST, total=payment.amount)
                            if splits is not None:
                                save_splits(payment, splits)
                        except SplitValidationError:
                            pass

                    try:
                        from members.utils.scheduled_blocks import sync_payment_due_device_access
                        sync_payment_due_device_access(payment, requested_by=request.user)
                    except Exception:
                        pass

                    changes = []
                    if before_amount != payment.amount:
                        changes.append(f"Amount: ₹{before_amount} → ₹{payment.amount}")
                    if before_date != payment.payment_date:
                        changes.append(f"Date: {before_date.strftime('%d-%m-%Y')} → {payment.payment_date.strftime('%d-%m-%Y')}")
                    if before_method != payment.payment_method:
                        changes.append(f"Method: {before_method} → {payment.get_payment_method_display()}")
                    if before_type != payment.payment_type:
                        changes.append(f"Type: {before_type} → {payment.get_payment_type_display()}")

                    change_summary = ", ".join(changes) if changes else "Payment details updated"
                    log_activity(
                        user=request.user,
                        action='Payment Updated',
                        description=f'Updated payment for {payment.member.name}: {change_summary}',
                        request=request
                    )
                    messages.success(request, "Payment record updated successfully")
                return _payment_action_done(request, pk)
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(request, client_safe_error(e, action='update this payment'))
    else:
        form = PaymentHistoryForm(instance=payment, member=payment.member, is_adding=False, user=request.user)

    sale = _payment_sale_context(request)
    existing_splits = []
    if sale['can_split']:
        from members.utils.payment_splits import reconcile_split_rows_to_paid
        raw_splits = [
            {'method': s.payment_method, 'amount': s.amount, 'upi_or_ref': s.upi_or_ref or ''}
            for s in payment.mode_splits.order_by('line_no')
        ]
        reconciled = reconcile_split_rows_to_paid(raw_splits, payment.amount)
        existing_splits = [
            {
                'method': row['method'],
                'amount': f"{row['amount']:.2f}",
                'upi_or_ref': row.get('upi_or_ref') or '',
            }
            for row in reconciled
        ]
    ctx = _payment_panel_context(request, pk, {
        'form': form,
        'member': payment.member,
        'payment': payment,
        'split_rows': existing_splits,
        **sale,
        **_payment_seed(payment),
    })
    template = 'members/payment_form_panel.html' if ctx['panel'] else 'members/payment_form.html'
    status = 400 if request.method == 'POST' and ctx['panel'] else 200
    return render(request, template, ctx, status=status)

@login_required
@require_http_methods(['GET', 'POST'])
def collect_member_dues(request, pk):
    """Collect outstanding rem with renew-style payment capture (method / splits / extras).

    Balance receipts are linked to the same membership period + payment type as each
    original invoice. Clearing rem cancels payment-due BLOCK and can UNBLOCK.
    """
    if not has_model_permission(request.user, 'PaymentHistory', 'collect_dues'):
        raise PermissionDenied("You do not have permission to collect dues.")

    from members.utils.collect_dues import (
        apply_dues_collection,
        dues_summary,
        pending_dues_qs,
    )

    member = get_object_or_404(Member.objects, pk=pk)

    def _dues_next():
        next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
        if next_url.startswith('/'):
            return next_url
        return _payments_home_url(pk)

    original_id = None
    raw_oid = (request.POST.get('original') or request.GET.get('original') or '').strip()
    if raw_oid.isdigit():
        original_id = int(raw_oid)

    pending = list(pending_dues_qs(member, payment_id=original_id))
    summary = dues_summary(pending)
    if not summary['lines']:
        messages.info(request, f'No pending dues for {member.name}.')
        if _wants_payment_panel(request) and request.method == 'GET':
            return JsonResponse({'ok': False, 'error': 'No pending dues.', 'redirect': _dues_next()})
        return redirect(_dues_next())

    total_due = summary['total']
    first = summary['lines'][0]['payment']
    allow_splits = len(summary['lines']) == 1

    form_kwargs = {
        'member': member,
        'is_adding': True,
        'user': request.user,
        'initial': {
            'payment_date': timezone.localdate(),
            'invoice_date': timezone.localdate(),
            'amount': total_due,
            'rem_amount': Decimal('0'),
            'payment_type': first.payment_type,
            'period': first.period_id,
            'payment_method': 'OTHER',
            'generate_invoice': False,
            'notes': '',
        },
    }

    def _prepare_collect_form(form):
        # Rem stays on the open invoice; this receipt is always fully paid.
        if 'rem_amount' in form.fields:
            form.fields['rem_amount'].required = False
            form.fields['rem_amount'].initial = Decimal('0')
        if 'rem_amount_due_date' in form.fields:
            form.fields['rem_amount_due_date'].required = False
        # Period / type are taken from each open invoice in apply_dues_collection.
        for name in ('period', 'payment_type', 'discount_amount', 'coupon_code',
                     'apply_taxes', 'surcharge_amount', 'generate_invoice'):
            if name in form.fields:
                del form.fields[name]
        # Keep ModelForm Meta.fields in sync — otherwise _post_clean/construct_instance
        # KeyErrors on deleted model fields (e.g. apply_taxes).
        meta = getattr(form, '_meta', None)
        if meta is not None and meta.fields is not None:
            meta.fields = tuple(f for f in meta.fields if f in form.fields)

    if request.method == 'POST':
        post = request.POST.copy()
        post['rem_amount'] = '0'
        post['rem_amount_due_date'] = ''
        post['payment_type'] = first.payment_type
        if first.period_id:
            post['period'] = str(first.period_id)
        form = PaymentHistoryForm(post, member=member, is_adding=True, user=request.user)
        _prepare_collect_form(form)
        if form.is_valid():
            try:
                paid = form.cleaned_data.get('amount') or Decimal('0')
                method = (form.cleaned_data.get('payment_method') or 'CASH').strip().upper()
                extras = {
                    'transaction_id': form.cleaned_data.get('transaction_id') or '',
                    'bank_name': form.cleaned_data.get('bank_name') or '',
                    'cheque_number': form.cleaned_data.get('cheque_number') or '',
                    'approve_code': form.cleaned_data.get('approve_code') or '',
                    'card_type': form.cleaned_data.get('card_type') or '',
                    'upi_or_ref': form.cleaned_data.get('upi_or_ref') or '',
                }
                splits = None
                split_error = None
                if allow_splits and has_model_permission(request.user, 'PaymentHistory', 'split_payment'):
                    from members.utils.payment_splits import SplitValidationError, parse_splits
                    try:
                        parsed = parse_splits(request.POST, total=paid)
                        if parsed:
                            splits = parsed
                    except SplitValidationError as exc:
                        split_error = str(exc)
                if split_error:
                    form.add_error(None, split_error)
                else:
                    result = apply_dues_collection(
                        member=member,
                        pending=pending,
                        amount=paid,
                        payment_date=form.cleaned_data.get('payment_date') or timezone.localdate(),
                        payment_method=method,
                        extras=extras,
                        notes=form.cleaned_data.get('notes') or '',
                        created_by=request.user,
                        request=request,
                        splits=splits,
                        generate_invoice=False,
                    )
                    for bp in result['created']:
                        log_audit(
                            model_name='PaymentHistory',
                            object_id=bp.pk,
                            action='CREATE',
                            after_data={
                                'member_id': member.pk,
                                'amount': str(bp.amount),
                                'rem_amount': '0',
                                'payment_date': bp.payment_date.isoformat() if bp.payment_date else '',
                                'payment_type': bp.payment_type,
                                'period_id': bp.period_id,
                                'payment_method': bp.payment_method,
                                'clears_payment_id': bp.clears_payment_id,
                                'notes': bp.notes or '',
                            },
                            user=request.user,
                            request=request,
                            reason='Dues collected (balance payment)',
                        )
                    log_activity(
                        user=request.user,
                        action='Dues Collected',
                        description=(
                            f"Collected ₹{result['total_collected']} pending balance for {member.name} "
                            f"({len(result['created'])} receipt"
                            f"{'s' if len(result['created']) != 1 else ''}, {method})"
                        ),
                        request=request,
                    )
                    messages.success(
                        request,
                        f"Collected ₹{result['total_collected']:,.2f} from {member.name}. "
                        f"Linked to the open invoice"
                        f"{'s' if len(result['cleared']) != 1 else ''} and door access updated if needed.",
                    )
                    try:
                        from members.utils.member_notify import schedule_notify_after_sale

                        _bal = result['created'][0] if result.get('created') else None
                        schedule_notify_after_sale(
                            member,
                            kind='balance',
                            membership=getattr(_bal, 'period', None) if _bal else None,
                            payment=_bal,
                        )
                    except Exception:
                        pass
                    if _wants_payment_panel(request):
                        return JsonResponse({'ok': True, 'redirect': _dues_next()})
                    return redirect(_dues_next())
            except ValueError as exc:
                form.add_error(None, str(exc))
            except Exception as exc:
                from django.core.exceptions import ValidationError
                if isinstance(exc, ValidationError):
                    if hasattr(exc, 'error_dict'):
                        for field, errors in exc.error_dict.items():
                            for error in errors:
                                form.add_error(field if field in form.fields else None, error)
                    else:
                        for error in getattr(exc, 'error_list', [exc]):
                            form.add_error(None, error)
                else:
                    from members.utils.client_messages import client_safe_error
                    messages.error(request, client_safe_error(exc, action='collect dues'))
        elif not _wants_payment_panel(request):
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = PaymentHistoryForm(**form_kwargs)
        _prepare_collect_form(form)

    sale = _payment_sale_context(request)
    sale = {**sale, 'can_apply_discount': False}
    if not allow_splits:
        sale = {**sale, 'can_split': False}
    ctx = _payment_panel_context(request, pk, {
        'form': form,
        'member': member,
        'payment': None,
        'collect_dues': True,
        'dues_summary': summary,
        'dues_original_id': original_id or '',
        'form_title': 'Collect dues',
        'split_rows': [],
        **sale,
        **_payment_seed(None),
        'seed_bill': f'{total_due:.2f}',
        'seed_paid': f'{total_due:.2f}',
        'seed_method': 'OTHER',
    })
    next_keep = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if next_keep.startswith('/'):
        ctx['payments_next'] = next_keep
    template = 'members/payment_form_panel.html' if ctx['panel'] else 'members/payment_form.html'
    status = 400 if request.method == 'POST' and ctx['panel'] else 200
    return render(request, template, ctx, status=status)


@login_required
def add_payment(request, pk):
    if not has_model_permission(request.user, 'PaymentHistory', 'add'):
        raise PermissionDenied("You do not have permission to add payments.")
    member = get_object_or_404(Member.objects, pk=pk)
    
    if request.method == 'POST':
        form = PaymentHistoryForm(request.POST, member=member, is_adding=True, user=request.user)
        if form.is_valid():
            try:
                _strip_payment_discount(request, form.cleaned_data, form=form)
                # Create new payment
                payment = form.save(commit=False)
                payment.member = member
                payment.created_by = request.user
                _apply_cleaned_money_fields(payment, form.cleaned_data)
                if payment.rem_amount in [None, '']:
                    payment.rem_amount = 0
                
                # Validate the payment before saving
                from django.core.exceptions import ValidationError
                try:
                    payment.full_clean()
                except ValidationError as e:
                    # Convert model validation errors to form errors
                    if hasattr(e, 'error_dict'):
                        for field, errors in e.error_dict.items():
                            for error in errors:
                                form.add_error(field, error)
                    else:
                        # Non-field errors
                        for error in e.error_list:
                            form.add_error(None, error)
                    raise
                
                coupon = getattr(form, '_resolved_coupon', None)
                discount = getattr(form, '_coupon_discount', None)
                if coupon and discount is not None:
                    from members.utils.coupons import stamp_payment_coupon
                    stamp_payment_coupon(payment, coupon, discount)
                
                payment.save()

                # Stamp invoice lines when linked to a membership (sale snapshot).
                if payment.period_id and not payment.refers_to_id and not payment.clears_payment_id:
                    try:
                        from members.utils.invoice_lines import (
                            create_invoice_lines,
                            line_spec_from_period,
                        )
                        from members.utils.package_pricing import package_list_price

                        line_amount = payment.amount or Decimal('0')
                        pkg = getattr(payment.period, 'package', None)
                        if pkg is not None and (payment.payment_type or '') in (
                            'GYM', 'PP', 'UPGRADE', 'RESALE',
                        ):
                            rack = package_list_price(pkg)
                            if rack > 0:
                                line_amount = rack
                        create_invoice_lines(
                            payment,
                            [
                                line_spec_from_period(
                                    period=payment.period,
                                    amount=line_amount,
                                    package=pkg,
                                    line_no=1,
                                )
                            ],
                        )
                    except Exception:
                        pass

                # Save split-mode rows if the user has permission and submitted them
                if has_model_permission(request.user, 'PaymentHistory', 'split_payment'):
                    from members.utils.payment_splits import parse_splits, save_splits, SplitValidationError
                    try:
                        splits = parse_splits(request.POST, total=payment.amount)
                        if splits:
                            save_splits(payment, splits)
                    except SplitValidationError:
                        pass  # client-side JS validates; silently ignore malformed server posts

                try:
                    from members.utils.scheduled_blocks import sync_payment_due_device_access
                    sync_payment_due_device_access(payment, requested_by=request.user)
                except Exception:
                    pass

                # Log the payment creation
                log_audit(
                    model_name='PaymentHistory',
                    object_id=payment.pk,
                    action='CREATE',
                    after_data={
                        'member_id': member.pk,
                        'amount': str(payment.amount),
                        'rem_amount': str(payment.rem_amount),
                        'payment_date': payment.payment_date.isoformat(),
                        'payment_type': payment.payment_type,
                        'notes': payment.notes,
                        'coupon_code': payment.coupon_code or '',
                        'discount_amount': str(payment.discount_amount) if payment.discount_amount is not None else '',
                    },
                    user=request.user,
                    request=request,
                    reason="New payment added"
                )

                # Log activity
                payment_details = f"₹{payment.amount} via {payment.get_payment_method_display() or 'Cash'}"
                if payment.period:
                    period_info = f" for {payment.period.membership_type} ({payment.period.start_date.strftime('%d-%m-%Y')} to {payment.period.end_date.strftime('%d-%m-%Y')})"
                else:
                    period_info = ""
                log_activity(
                    user=request.user,
                    action='Payment Added',
                    description=f'Added payment of {payment_details} for {member.name} ({payment.get_payment_type_display()}){period_info}',
                    request=request
                )
                
                messages.success(request, "New payment record added successfully")
                return _payment_action_done(request, pk)
            except ValidationError:
                # Validation errors are already added to form, just pass
                pass
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(request, client_safe_error(e, action='add this payment'))
        else:
            if not _wants_payment_panel(request):
                from members.utils.client_messages import flash_form_errors
                flash_form_errors(request, form)
    else:
        form = PaymentHistoryForm(member=member, is_adding=True, user=request.user)

    ctx = _payment_panel_context(request, pk, {
        'form': form,
        'member': member,
        'split_rows': [],
        **_payment_sale_context(request),
        **_payment_seed(None),
    })
    template = 'members/payment_form_panel.html' if ctx['panel'] else 'members/payment_form.html'
    status = 400 if request.method == 'POST' and ctx['panel'] else 200
    return render(request, template, ctx, status=status)

@login_required
def delete_payment(request, pk, payment_pk):
    """Delete a payment and all linked refunds."""
    if not has_model_permission(request.user, 'PaymentHistory', 'delete'):
        raise PermissionDenied("You do not have permission to delete payments.")
    
    member = get_object_or_404(Member.objects, pk=pk)
    payment = get_object_or_404(PaymentHistory.objects, pk=payment_pk, member=member)
    
    if request.method == 'POST':
        # Get all refunds linked to this payment
        linked_refunds = PaymentHistory.objects.filter(refers_to=payment)
        refund_count = linked_refunds.count()
        
        # Capture data before deletion for audit
        before_data = {
            'amount': str(payment.amount),
            'payment_date': payment.payment_date.isoformat() if payment.payment_date else None,
            'payment_type': payment.payment_type,
            'payment_method': payment.payment_method,
            'period_id': payment.period_id,
            'invoice_number': payment.invoice_number or '',
            'linked_refunds_count': refund_count,
        }
        
        # Delete all linked refunds first
        if refund_count > 0:
            linked_refunds.delete()
        
        # Log the deletion before actually deleting
        log_audit(
            model_name='PaymentHistory',
            object_id=payment.pk,
            action='DELETE',
            before_data=before_data,
            after_data=None,
            user=request.user,
            request=request,
            reason=f'Payment deleted for {member.name} (including {refund_count} linked refund(s))'
        )
        
        # Log activity
        payment_details = f"₹{payment.amount} via {payment.get_payment_method_display() or 'Cash'} on {payment.payment_date.strftime('%d-%m-%Y')}"
        refund_info = f" and {refund_count} linked refund record(s)" if refund_count > 0 else ""
        inv = (payment.invoice_number or '').strip()
        inv_info = f" [bill {inv}]" if inv else ""
        log_activity(
            user=request.user,
            action='Payment Deleted',
            description=(
                f'Deleted payment of {payment_details} for {member.name} '
                f'({payment.get_payment_type_display()}){refund_info}{inv_info}'
            ),
            request=request,
            additional_data={
                'payment_id': payment.pk,
                'invoice_number': inv,
                'member_id': member.pk,
            },
        )
        
        # Delete the payment itself
        payment.delete()
        
        if refund_count > 0:
            messages.success(request, f"Payment and {refund_count} linked refund(s) deleted successfully.")
        else:
            messages.success(request, "Payment deleted successfully.")
        return _payment_action_done(request, pk)

    linked_refunds = PaymentHistory.objects.filter(refers_to=payment)
    ctx = _payment_panel_context(request, pk, {
        'member': member,
        'payment': payment,
        'linked_refunds': linked_refunds,
        'refund_count': linked_refunds.count(),
    })
    template = 'members/payment_delete_panel.html' if ctx['panel'] else 'members/payment_confirm_delete.html'
    return render(request, template, ctx)

@login_required
def add_refund(request, pk, payment_pk):
    if not has_model_permission(request.user, 'PaymentHistory', 'refund'):
        raise PermissionDenied("You do not have permission to refund payments.")
    original = get_object_or_404(PaymentHistory.objects, pk=payment_pk, member_id=pk)
    # All payments can now be refunded since we removed status field

    if request.method == 'POST':
        form = PaymentRefundForm(request.POST)
        if form.is_valid():
            amount = form.cleaned_data['amount']
            notes = form.cleaned_data['notes']
            # Create a refund record; model clean() enforces constraints
            refund = PaymentHistory(
                member=original.member,
                period=original.period,
                payment_date=timezone.now().date(),
                amount=amount,
                rem_amount=original.rem_amount,  # snapshot unchanged; operator may adjust later
                payment_type=original.payment_type,
                payment_method=original.payment_method,
                transaction_id='',
                notes=notes,
                refers_to=original,
                created_by=request.user,
            )
            try:
                refund.full_clean()
                refund.save()

                # Fold remaining dues down so rem does not keep showing after a refund.
                # Cap at current rem — refund of paid cash does not create new rem.
                orig_rem = Decimal(str(original.rem_amount or 0))
                refund_amt = Decimal(str(amount))
                if orig_rem > 0 and refund_amt > 0:
                    new_rem = max(Decimal('0'), orig_rem - refund_amt)
                    PaymentHistory.objects.filter(pk=original.pk).update(rem_amount=new_rem)
                    original.rem_amount = new_rem

                total_refunded = (
                    PaymentHistory.objects.filter(refers_to=original)
                    .aggregate(total=Sum('amount'))['total']
                    or Decimal('0')
                )
                fully_refunded = total_refunded >= Decimal(str(original.amount or 0))
                if fully_refunded:
                    try:
                        from members.utils.scheduled_blocks import sync_payment_due_device_access
                        sync_payment_due_device_access(original, requested_by=request.user)
                    except Exception:
                        pass
                
                # Log the refund
                log_audit(
                    model_name='PaymentHistory',
                    object_id=refund.pk,
                    action='REFUND',
                    after_data={
                        'member_id': refund.member_id,
                        'period_id': refund.period_id,
                        'amount': str(refund.amount),
                        'payment_type': refund.payment_type,
                        'payment_method': refund.payment_method,
                        'refers_to_id': refund.refers_to_id,
                        'notes': refund.notes,
                        'original_rem_after': str(original.rem_amount or 0),
                        'fully_refunded': fully_refunded,
                    },
                    user=request.user,
                    request=request,
                    reason=f'Payment refund: {notes}'
                )
                
                # Log activity
                log_activity(
                    user=request.user,
                    action='Payment Refunded',
                    description=f'Processed refund of ₹{amount} for {original.member.name} (Original payment: ₹{original.amount} on {original.payment_date.strftime("%d-%m-%Y")} via {original.get_payment_method_display() or "Cash"})',
                    request=request
                )
                
                messages.success(request, f"Refund of ₹{amount} recorded.")
                return _payment_action_done(request, pk)
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(request, client_safe_error(e, action='record this refund'))
    else:
        form = PaymentRefundForm()

    ctx = _payment_panel_context(request, pk, {
        'form': form,
        'member': original.member,
        'payment': original,
    })
    template = 'members/payment_refund_panel.html' if ctx['panel'] else 'members/payment_refund_form.html'
    status = 400 if request.method == 'POST' and ctx['panel'] else 200
    return render(request, template, ctx, status=status)

def _renewal_package_meta_json():
    import json
    from members.models import MembershipPackage

    return json.dumps(
        {
            str(p.pk): {
                'duration_value': p.duration_value,
                'duration_unit': p.duration_unit,
                'rack_rate': str(p.rack_rate),
                'base_rate': str(p.base_rate),
                'program_type': p.program_type,
                'legacy_plan': p.legacy_plan_label(),
                'category': p.category,
                'tax_rate_percent': str(p.tax_rate_percent or 0),
            }
            for p in MembershipPackage.objects.filter(is_active=True)
        }
    )


@login_required
def renew_member(request, pk):
    """Renew / sell membership on an existing member file."""
    if not has_model_permission(request.user, 'Member', 'renew'):
        raise PermissionDenied("You do not have permission to renew members.")
    if not has_model_permission(request.user, 'MemberMembership', 'add'):
        raise PermissionDenied("You do not have permission to add membership periods.")
    # Ensure the `request` object is passed correctly to the `renew_member` function
    if not request:
        raise ValueError("The `request` object is missing. Ensure it is passed correctly.")
        
    member = get_object_or_404(Member.objects, pk=pk)
    package_meta_json = _renewal_package_meta_json()
    today = timezone.now().date()

    _can_apply_discount = has_model_permission(request.user, 'PaymentHistory', 'discount')

    def _sale_form_context(form_obj):
        from members.forms import PAYMENT_METHOD_EXTRA_FIELD_NAMES
        from members.package_picker import packages_by_category
        from members.registration_views import _mode_extras_json, _sale_sheet_catalog
        from members.sale_ui import member_sale_copy, renew_gp_payment_field_names

        selected_pkg = None
        if form_obj.is_bound:
            selected_pkg = form_obj.data.get('package')
        elif getattr(form_obj, 'initial', None):
            selected_pkg = form_obj.initial.get('package')
        gp_qs = form_obj.fields['package'].queryset
        from members.utils.reg_no_reassign import can_change_member_reg_no

        ctx = {
            'form': form_obj,
            'member': member,
            'has_pp': has_pp,
            'membership_status': get_membership_status_data(member),
            'package_meta_json': package_meta_json,
            'gp_packages_by_category': packages_by_category(
                gp_qs, selected_id=selected_pkg
            ),
            'sale_copy': member_sale_copy(),
            'payment_extra_field_names': PAYMENT_METHOD_EXTRA_FIELD_NAMES,
            'gp_payment_field_names': renew_gp_payment_field_names(),
            'can_apply_discount': _can_apply_discount,
            'can_split': has_model_permission(request.user, 'PaymentHistory', 'split_payment'),
            'can_change_member_reg_no': can_change_member_reg_no(request.user),
            'split_rows': [],
            'mode_extras_json': _mode_extras_json(),
        }
        ctx.update(_sale_sheet_catalog())
        return ctx

    # Check if member has any previous PP membership
    pp_membership = member.memberships.filter(membership_type='Personal Programme').first()
    has_pp = bool(pp_membership)
    pp_payment = None
    if pp_membership:
        pp_payment = member.payments.filter(payment_type='PP', payment_date=pp_membership.start_date).first()
    if request.method == 'POST':
        form = RenewalForm(request.POST, request.FILES, member=member, user=request.user)
        if form.is_valid():
            class _SaleAbort(Exception):
                """Validation failure after writes started — rolls back the atomic block."""

                def __init__(self, message):
                    self.message = message

            try:
                with transaction.atomic():
                    from members.sale_profile import apply_member_sale_profile
                    apply_member_sale_profile(member, form.cleaned_data, request.FILES)

                    # Strip discount/coupon if user lacks permission (server-side guard)
                    if not _can_apply_discount:
                        _strip_payment_discount(request, form.cleaned_data, form=form)

                    selected_program = form.cleaned_data.get('program_selection', 'GP')
                    invoice_payment = None

                    # Only get GP fields if GP is selected
                    plan = None
                    months_duration = None
                    renewal_start_date = None
                    renewal_end_date = None
                    amount = 0
                    rem_amount = 0
                    payment_method = 'CASH'
                    transaction_id = ''
                    notes = ''

                    package = form.cleaned_data.get('package')
                    add_on_days = int(form.cleaned_data.get('add_on_days') or 0)
                    if selected_program == 'GP':
                        plan = form.cleaned_data.get('plan')
                        if package:
                            plan = package.legacy_plan_label()
                        months_duration = form.cleaned_data.get('months_duration') if plan == 'Custom' else None
                        renewal_start_date = form.cleaned_data.get('renewal_start_date')
                        renewal_end_date = form.cleaned_data.get('renewal_end_date')
                        if package and renewal_start_date:
                            renewal_end_date = package.compute_end_date(
                                renewal_start_date, add_on_days=add_on_days
                            )
                        amount = form.cleaned_data.get('amount', 0) if form.cleaned_data.get('amount') not in [None, ''] else 0
                        rem_amount = form.cleaned_data.get('rem_amount', 0) if form.cleaned_data.get('rem_amount') not in [None, ''] else 0
                        payment_method = form.cleaned_data.get('payment_method', 'CASH')
                        transaction_id = form.cleaned_data.get('transaction_id', '')
                        notes = form.cleaned_data.get('notes', '')

                    # Coupon already applied in RenewalForm.clean (SSOT helpers).
                    renewal_coupon = getattr(form, '_resolved_coupon', None)
                    renewal_discount = getattr(form, '_coupon_discount', None)

                    from members.utils.member_create import next_invoice_number

                    # Programme card is the source of truth (hidden renew_gp/pp flags are JS helpers).
                    renew_gp_value = selected_program == 'GP'
                    if selected_program == 'PP':
                        if has_pp:
                            form.cleaned_data['renew_pp'] = True
                            form.cleaned_data['add_pp'] = False
                        else:
                            form.cleaned_data['add_pp'] = True
                            form.cleaned_data['renew_pp'] = False

                    # Process based on selection: GP or PP
                    if selected_program == 'GP' and renew_gp_value:
                        # Centralized same-type validation (allow GP with PP)
                        from .models import MemberMembership as MM
                        is_valid, error_message = MM.validate_membership_overlap(
                            member=member,
                            membership_type='Gym',
                            program_type='GP',
                            start_date=renewal_start_date,
                            end_date=renewal_end_date,
                        )
                        if not is_valid:
                            raise _SaleAbort(error_message)

                        # Create a new Gym membership period instead of a separate renewal record
                        trainer = form.cleaned_data.get('trainer')
                        new_gp_period = MemberMembership.objects.create(
                            member=member,
                            package=package,
                            membership_type='Gym',
                            plan=(f"{months_duration} Months" if plan == 'Custom' and months_duration else plan),
                            program_type='GP',
                            start_date=renewal_start_date,
                            end_date=renewal_end_date,
                            add_on_days=add_on_days,
                            trainer=trainer,
                            status=MemberMembership.STATUS_ACTIVE,
                        )

                        generate_invoice = form.cleaned_data.get('generate_invoice', True)
                        if generate_invoice is None:
                            generate_invoice = True
                        apply_taxes = False
                        cgst = sgst = None
                        pay_date = form.cleaned_data.get('payment_date') or renewal_start_date
                        inv_date = form.cleaned_data.get('invoice_date') or pay_date
                        gp_notes = (notes or '').strip()
                        # Create payment record for GP renewal/resale using start date
                        invoice_payment = PaymentHistory(
                            member=member,
                            period=new_gp_period,
                            payment_date=pay_date,
                            invoice_date=inv_date,
                            amount=amount,
                            rem_amount=rem_amount,
                            discount_amount=form.cleaned_data.get('discount_amount') or None,
                            rem_amount_due_date=form.cleaned_data.get('rem_amount_due_date'),
                            payment_type='GYM',
                            payment_method=payment_method,
                            transaction_id=transaction_id,
                            bank_name=(form.cleaned_data.get('bank_name') or '').strip(),
                            cheque_number=(form.cleaned_data.get('cheque_number') or '').strip(),
                            approve_code=(form.cleaned_data.get('approve_code') or '').strip(),
                            card_type=(form.cleaned_data.get('card_type') or '').strip(),
                            upi_or_ref=(form.cleaned_data.get('upi_or_ref') or '').strip(),
                            apply_taxes=False,
                            generate_invoice=bool(generate_invoice),
                            invoice_number=next_invoice_number() if generate_invoice else '',
                            cgst_amount=cgst,
                            sgst_amount=sgst,
                            notes=gp_notes,
                            created_by=request.user,
                        )
                        if renewal_coupon and renewal_discount is not None:
                            from members.utils.coupons import stamp_payment_coupon
                            stamp_payment_coupon(invoice_payment, renewal_coupon, renewal_discount)
                        invoice_payment.save()
                        from members.utils.invoice_lines import create_invoice_lines, line_spec_from_period
                        gp_line_amount = amount
                        if form.cleaned_data.get('add_pp') or form.cleaned_data.get('renew_pp'):
                            from members.utils.combined_programme import combined_sale_money

                            _combo = combined_sale_money(
                                gp_package=package,
                                pp_package=form.cleaned_data.get('pp_package'),
                                amount=amount,
                                rem_amount=rem_amount,
                                pp_amount=form.cleaned_data.get('pp_amount'),
                                pp_rem_amount=form.cleaned_data.get('pp_rem_amount'),
                                discount=form.cleaned_data.get('discount_amount') or 0,
                            )
                            gp_line_amount = _combo['gp_line']
                            invoice_payment.amount = _combo['paid']
                            invoice_payment.rem_amount = _combo['rem']
                            invoice_payment.save(update_fields=['amount', 'rem_amount'])
                        create_invoice_lines(
                            invoice_payment,
                            [
                                line_spec_from_period(
                                    period=new_gp_period,
                                    amount=gp_line_amount,
                                    package=package,
                                    line_no=1,
                                )
                            ],
                        )
                        # Save split-mode rows for renewal
                        if has_model_permission(request.user, 'PaymentHistory', 'split_payment'):
                            from members.utils.payment_splits import parse_splits, save_splits, SplitValidationError
                            try:
                                splits = parse_splits(request.POST, total=invoice_payment.amount)
                                if splits:
                                    save_splits(invoice_payment, splits)
                            except SplitValidationError:
                                pass

                    # GP cart + PP add-on/renew on same submit → merge into one Bill No.
                if (
                    selected_program == 'GP'
                    and invoice_payment
                    and (
                        form.cleaned_data.get('add_pp')
                        or form.cleaned_data.get('renew_pp')
                    )
                ):
                    pp_package = form.cleaned_data.get('pp_package')
                    pp_plan = form.cleaned_data.get('pp_plan')
                    pp_start_date = form.cleaned_data.get('pp_start_date')
                    pp_end_date = form.cleaned_data.get('pp_end_date')
                    if pp_package and pp_start_date:
                        pp_plan = pp_package.legacy_plan_label()
                        pp_end_date = pp_package.compute_end_date(pp_start_date)
                    pp_amount = form.cleaned_data.get('pp_amount')
                    pp_rem_amount = (
                        form.cleaned_data.get('pp_rem_amount')
                        if form.cleaned_data.get('pp_rem_amount') not in [None, '']
                        else 0
                    )
                    if pp_plan and pp_start_date and pp_end_date and pp_amount not in [None, '']:
                        from .models import MemberMembership as MM
                        is_valid, error_message = MM.validate_membership_overlap(
                            member=member,
                            membership_type='Personal Programme',
                            program_type='PP',
                            start_date=pp_start_date,
                            end_date=pp_end_date,
                        )
                        if not is_valid:
                            raise _SaleAbort(error_message)
                        new_pp_period = MemberMembership.objects.create(
                            member=member,
                            package=pp_package,
                            membership_type='Personal Programme',
                            plan=pp_plan,
                            program_type='PP',
                            start_date=pp_start_date,
                            end_date=pp_end_date,
                            status=MemberMembership.STATUS_ACTIVE,
                        )
                        from decimal import Decimal as _D
                        from members.utils.invoice_lines import (
                            create_invoice_lines,
                            line_spec_from_period,
                        )
                        existing_specs = [
                            line_spec_from_period(
                                period=invoice_payment.period,
                                amount=invoice_payment.amount,
                                package=getattr(invoice_payment.period, 'package', None) or package,
                                line_no=1,
                            )
                        ]
                        from members.utils.combined_programme import combined_sale_money

                        _combo = combined_sale_money(
                            gp_package=package,
                            pp_package=pp_package,
                            amount=amount,
                            rem_amount=rem_amount,
                            pp_amount=pp_amount,
                            pp_rem_amount=pp_rem_amount,
                            discount=form.cleaned_data.get('discount_amount') or 0,
                        )
                        existing_specs[0]['amount'] = _combo['gp_line']
                        existing_specs.append(
                            line_spec_from_period(
                                period=new_pp_period,
                                amount=_combo['pp_line'],
                                package=pp_package,
                                line_no=2,
                            )
                        )
                        invoice_payment.amount = _combo['paid']
                        invoice_payment.rem_amount = _combo['rem']
                        invoice_payment.apply_taxes = False
                        invoice_payment.cgst_amount = None
                        invoice_payment.sgst_amount = None
                        invoice_payment.save(update_fields=[
                            'amount', 'rem_amount', 'apply_taxes', 'cgst_amount', 'sgst_amount',
                        ])
                        create_invoice_lines(invoice_payment, existing_specs)

                if selected_program == 'PP' and has_pp:
                    if form.cleaned_data.get('renew_pp'):
                        pp_package = form.cleaned_data.get('pp_package')
                        pp_plan = form.cleaned_data.get('pp_plan')
                        pp_start_date = form.cleaned_data.get('pp_start_date')
                        pp_end_date = form.cleaned_data.get('pp_end_date')
                        if pp_package and pp_start_date:
                            pp_plan = pp_package.legacy_plan_label()
                            pp_end_date = pp_package.compute_end_date(pp_start_date)
                        pp_amount = form.cleaned_data.get('pp_amount')
                        pp_rem_amount = form.cleaned_data.get('pp_rem_amount') if form.cleaned_data.get('pp_rem_amount') not in [None, ''] else 0
                        pp_payment_method = form.cleaned_data.get('pp_payment_method', 'CASH')
                        pp_transaction_id = form.cleaned_data.get('pp_transaction_id', '')
                        pp_notes = form.cleaned_data.get('pp_notes', '')
                        pp_pay_type = 'PP'
                        # Centralized same-type validation for PP
                        from .models import MemberMembership as MM
                        if pp_plan and pp_start_date and pp_end_date:
                            is_valid, error_message = MM.validate_membership_overlap(
                                member=member,
                                membership_type='Personal Programme',
                                program_type='PP',
                                start_date=pp_start_date,
                                end_date=pp_end_date,
                            )
                            if not is_valid:
                                raise _SaleAbort(error_message)
                            # Create a new PP membership period
                            new_pp_period = MemberMembership.objects.create(
                                member=member,
                                package=pp_package,
                                membership_type='Personal Programme',
                                plan=pp_plan,
                                program_type='PP',
                                start_date=pp_start_date,
                                end_date=pp_end_date,
                                status=MemberMembership.STATUS_ACTIVE,
                            )
                        if pp_amount not in [None, ''] and pp_plan and pp_start_date and pp_end_date:
                            # Always a new bill on the new period — never reuse a same-day
                            # PP payment (that destroyed prior invoice lines / period links).
                            cgst, sgst = None, None
                            stamped_pp_notes = (pp_notes or '').strip()
                            invoice_payment = PaymentHistory.objects.create(
                                member=member,
                                period=new_pp_period,
                                payment_date=pp_start_date,
                                amount=pp_amount,
                                rem_amount=pp_rem_amount,
                                rem_amount_due_date=form.cleaned_data.get('rem_amount_due_date'),
                                discount_amount=form.cleaned_data.get('discount_amount') or None,
                                apply_taxes=False,
                                payment_type=pp_pay_type,
                                payment_method=pp_payment_method,
                                transaction_id=pp_transaction_id,
                                invoice_number=next_invoice_number(),
                                cgst_amount=cgst,
                                sgst_amount=sgst,
                                notes=stamped_pp_notes,
                                created_by=request.user,
                            )
                            pp_payment = invoice_payment
                            from members.utils.invoice_lines import (
                                create_invoice_lines,
                                line_spec_from_period,
                            )
                            create_invoice_lines(
                                invoice_payment,
                                [
                                    line_spec_from_period(
                                        period=new_pp_period,
                                        amount=pp_amount,
                                        package=pp_package,
                                        line_no=1,
                                    )
                                ],
                            )
                            messages.success(
                                request,
                                f"Personal Programme membership renewed successfully for {member.name}!",
                            )
                elif selected_program == 'PP' and not has_pp:
                    if form.cleaned_data.get('add_pp'):
                        pp_package = form.cleaned_data.get('pp_package')
                        pp_plan = form.cleaned_data.get('pp_plan')
                        pp_start_date = form.cleaned_data.get('pp_start_date')
                        pp_end_date = form.cleaned_data.get('pp_end_date')
                        if pp_package and pp_start_date:
                            pp_plan = pp_package.legacy_plan_label()
                            pp_end_date = pp_package.compute_end_date(pp_start_date)
                        pp_amount = form.cleaned_data.get('pp_amount')
                        pp_rem_amount = form.cleaned_data.get('pp_rem_amount') if form.cleaned_data.get('pp_rem_amount') not in [None, ''] else 0
                        pp_payment_method = form.cleaned_data.get('pp_payment_method', 'CASH')
                        pp_transaction_id = form.cleaned_data.get('pp_transaction_id', '')
                        default_pp_note = 'PP payment on renewal'
                        pp_notes = form.cleaned_data.get('pp_notes', default_pp_note)
                        # Centralized same-type validation for PP add
                        from .models import MemberMembership as MM
                        if pp_plan and pp_start_date and pp_end_date:
                            is_valid, error_message = MM.validate_membership_overlap(
                                member=member,
                                membership_type='Personal Programme',
                                program_type='PP',
                                start_date=pp_start_date,
                                end_date=pp_end_date,
                            )
                            if not is_valid:
                                raise _SaleAbort(error_message)
                            new_pp_period = MemberMembership.objects.create(
                                member=member,
                                package=pp_package,
                                membership_type='Personal Programme',
                                plan=pp_plan,
                                program_type='PP',
                                start_date=pp_start_date,
                                end_date=pp_end_date,
                                status=MemberMembership.STATUS_ACTIVE,
                            )
                            if pp_amount not in [None, '']:
                                cgst, sgst = None, None
                                stamped_pp_notes = (pp_notes or '').strip()
                                invoice_payment = PaymentHistory.objects.create(
                                    member=member,
                                    period=new_pp_period,
                                    payment_date=pp_start_date,
                                    amount=pp_amount,
                                    rem_amount=pp_rem_amount,
                                    rem_amount_due_date=form.cleaned_data.get('rem_amount_due_date'),
                                    discount_amount=form.cleaned_data.get('discount_amount') or None,
                                    apply_taxes=False,
                                    payment_type='PP',
                                    payment_method=pp_payment_method,
                                    transaction_id=pp_transaction_id,
                                    invoice_number=next_invoice_number(),
                                    cgst_amount=cgst,
                                    sgst_amount=sgst,
                                    notes=stamped_pp_notes,
                                    created_by=request.user,
                                )
                                pp_payment = invoice_payment
                                from members.utils.invoice_lines import (
                                    create_invoice_lines,
                                    line_spec_from_period,
                                )
                                create_invoice_lines(
                                    invoice_payment,
                                    [
                                        line_spec_from_period(
                                            period=new_pp_period,
                                            amount=pp_amount,
                                            package=pp_package,
                                            line_no=1,
                                        )
                                    ],
                                )

                from members.utils.reg_no_reassign import maybe_reissue_from_sale_form

                _reissue_payment = locals().get('invoice_payment') or locals().get('pp_payment')
                maybe_reissue_from_sale_form(
                    member,
                    cleaned_data=form.cleaned_data,
                    actor=request.user,
                    source='renew',
                    payment=_reissue_payment,
                    request=request,
                )

                # Expiry + payment-due schedules, then durable push (no Cloudinary wait on Save).
                try:
                    from members.utils.device_access import schedule_reader_sync_after_sale

                    _new_period = locals().get('new_gp_period') or locals().get('new_pp_period')
                    _due_payments = []
                    if locals().get('invoice_payment'):
                        _due_payments.append(invoice_payment)
                    if locals().get('pp_payment'):
                        _due_payments.append(pp_payment)
                    _primary_pay = _due_payments[0] if _due_payments else None
                    for _pay in _due_payments[1:]:
                        try:
                            from members.utils.scheduled_blocks import sync_payment_due_device_access
                            sync_payment_due_device_access(_pay, requested_by=request.user)
                        except Exception:
                            pass
                    schedule_reader_sync_after_sale(
                        member,
                        membership=_new_period,
                        payment=_primary_pay,
                        requested_by=request.user,
                        detail='auto: membership renewed — push to reader',
                        enroll_mode='renewal',
                    )
                except Exception:
                    pass  # Never block renewal on device errors

                try:
                    from members.utils.member_notify import schedule_notify_after_sale

                    schedule_notify_after_sale(
                        member,
                        kind='renew',
                        membership=locals().get('new_gp_period') or locals().get('new_pp_period'),
                        payment=locals().get('invoice_payment') or locals().get('pp_payment'),
                    )
                except Exception:
                    pass

                messages.success(
                    request,
                    f"Membership renewed successfully for {member.name}",
                )
                if invoice_payment and member.phone:
                    request.session['offer_invoice_whatsapp'] = True
                    return redirect(
                        'members:generate_invoice',
                        pk=pk,
                        payment_pk=invoice_payment.pk,
                    )
                    return redirect('members:member_detail', pk=pk)
            except _SaleAbort as abort:
                messages.error(request, abort.message)
                return render(request, 'members/renewal_form.html', _sale_form_context(form))
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(
                    request,
                    client_safe_error(
                        e,
                        action='renew this membership',
                    ),
                )
                return render(request, 'members/renewal_form.html', _sale_form_context(form))
        else:
            # Form is invalid — always client-friendly wording (never JSON dumps).
            if form.errors:
                from members.utils.client_messages import flash_form_errors
                flash_form_errors(request, form)

            return render(request, 'members/renewal_form.html', _sale_form_context(form))
    else:
        # Get the latest membership plan
        latest_membership = member.memberships.filter(membership_type='Gym').order_by('-end_date').first()
        initial_package = latest_membership.package if latest_membership else None
        initial = {
            'plan': (
                initial_package.legacy_plan_label()
                if initial_package
                else (latest_membership.plan if latest_membership else 'Monthly')
            ),
            'package': initial_package.pk if initial_package else None,
            'renewal_start_date': today,
            'renewal_end_date': (
                initial_package.compute_end_date(today) if initial_package else ''
            ),
            'add_on_days': 0,
            'amount': initial_package.rack_rate if initial_package else None,
        }
        if pp_membership:
            pp_pkg = pp_membership.package
            initial.update({
                'pp_plan': pp_pkg.legacy_plan_label() if pp_pkg else pp_membership.plan,
                'pp_package': pp_pkg.pk if pp_pkg else None,
                'pp_start_date': today,
                'pp_end_date': pp_pkg.compute_end_date(today) if pp_pkg else '',
            })
            if pp_payment:
                initial.update({
                    'pp_amount': pp_payment.amount,
                    'pp_rem_amount': pp_payment.rem_amount,
                })
            elif pp_pkg:
                initial['pp_amount'] = pp_pkg.rack_rate
        form = RenewalForm(initial=initial, member=member, user=request.user)
    return render(request, 'members/renewal_form.html', _sale_form_context(form))

@login_required
def edit_renewal(request, member_pk, renewal_pk):
    raise PermissionDenied("Renewals are managed via memberships now.")

def get_whatsapp_birthday_link(member):
    """Generate WhatsApp link for birthday wishes"""
    # Require phone on member
    if not getattr(member, 'phone', None):
        return "javascript:alert('No phone number available for this member. Please add a valid 10-digit phone number.');"

    phone = re.sub(r'\D', '', str(member.phone))
    if len(phone) == 10:
        phone = '91' + phone
    if len(phone) != 12 or not phone.startswith('91'):
        return "javascript:alert('Invalid phone number format. Please update with a valid 10-digit Indian phone number.');"

    name = member.name or 'Member'
    
    # Calculate age if DOB is available
    age_text = ""
    if member.dob:
        today = timezone.now().date()
        years = today.year - member.dob.year
        if today.month < member.dob.month or (today.month == member.dob.month and today.day < member.dob.day):
            years -= 1
        if years > 0:
            age_text = f" on your {years}{'st' if years == 1 else 'nd' if years == 2 else 'rd' if years == 3 else 'th'} birthday"
    
    message = (
        f"🎉🎂 Happy Birthday{age_text}, {name}! 🎉🎂\n\n"
        f"On this special day, the entire {gym_name()} family wishes you a day filled with joy, happiness, and celebration!\n\n"
        f"Thank you for being a valuable member of our fitness community. Your dedication to your health and fitness journey is truly appreciated.\n\n"
        f"May your special day be as amazing as you are! Here's to another year of strength, growth, and success! 💪\n\n"
        f"Enjoy your day to the fullest!\n\n"
        f"With warm regards,\n"
        f"{gym_name()} Team 🏋️‍♂️"
    )

    try:
        url = f"https://web.whatsapp.com/send/?phone={phone}&text={quote(message)}"
        return url
    except Exception:
        return "javascript:alert('Error generating WhatsApp birthday link. Try direct messaging.');"


def get_whatsapp_reminder_link_for_membership(member, membership):
    """Generate WhatsApp reminder link for a specific membership."""
    # Require phone on member
    if not getattr(member, 'phone', None):
        return "javascript:alert('No phone number available for this member. Please add a valid 10-digit phone number.');"

    raw_phone = str(member.phone)
    phone = re.sub(r'\D', '', raw_phone)

    # Handle float-like strings (e.g., "9409089120.0") that produce an extra trailing zero after stripping
    if '.' in raw_phone and len(phone) == 11 and phone.endswith('0'):
        phone = phone[:-1]

    if len(phone) == 10:
        phone = '91' + phone
    if len(phone) != 12 or not phone.startswith('91'):
        return "javascript:alert('Invalid phone number format. Please update with a valid 10-digit Indian phone number.');"

    today = timezone.now().date()
    name = member.name or 'Member'

    # Use the provided membership
    if membership:
        # Build a duration-based label like the UI (e.g., "1 Month", "3 Days")
        try:
            start = getattr(membership, 'start_date', None)
            end = getattr(membership, 'end_date', None)
            duration_text = None
            if start and end:
                days = (end - start).days
                if days <= 1:
                    duration_text = '1 Day'
                # Only show days when membership is around 15-20 days
                elif 15 <= days <= 20:
                    duration_text = f'{days} Days'
                else:
                    # Calculate exact months by comparing year and month directly
                    year_diff = end.year - start.year
                    month_diff = end.month - start.month
                    day_diff = end.day - start.day
                    
                    # Total months from year and month difference
                    total_months = year_diff * 12 + month_diff
                    
                    # If the end day is before the start day, we haven't completed the month yet
                    if day_diff < 0:
                        total_months -= 1
                    
                    # Ensure we have at least 1 month if days >= 28 (approximately a month)
                    if total_months <= 0 and days >= 28:
                        total_months = 1
                    
                    # Handle edge cases
                    if total_months == 0:
                        # Less than a month but not in 15-20 day range
                        if days < 15:
                            duration_text = f'{days} Days'
                        else:
                            duration_text = '1 Month'
                    elif total_months == 1:
                        duration_text = '1 Month'
                    else:
                        duration_text = f'{total_months} Months'
            # Fallback to plan if dates missing
            if not duration_text:
                duration_text = membership.plan or 'membership'
        except Exception:
            duration_text = membership.plan or 'membership'
        
        # Determine membership type label
        membership_type_label = 'membership'
        if membership.program_type == 'PP' or membership.membership_type == 'Personal Programme':
            membership_type_label = 'Personal Programme (PP)'
        elif membership.program_type == 'GP' or membership.membership_type == 'Gym':
            membership_type_label = 'Gym (GP)'
        
        # Ensure label ends with 'membership' for clarity
        if not duration_text.lower().endswith('membership') and duration_text not in ['Annual', 'Quarterly']:
            plan = f"{duration_text} {membership_type_label}"
        else:
            plan = f"{duration_text} {membership_type_label}"
        membership_end_date = membership.end_date
    else:
        plan = 'membership'
        membership_end_date = None

    if membership_end_date:
        if membership_end_date < today:
            days_expired = (today - membership_end_date).days
            message = (
                f"Hello {name},\n\n"
                f"Your {plan} at {gym_name()} expired {days_expired} days ago on {membership_end_date.strftime('%d-%m-%Y')}.\n\n"
                f"We miss you at the gym! Please visit us soon to renew your membership and continue your fitness journey.\n\n"
                f"Contact us for special renewal offers.\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Thank you,\n{gym_name()}"
            )
        elif (membership_end_date - today).days <= 7:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"This is a friendly reminder that your {plan} at {gym_name()} expires in {days_left} days on {membership_end_date.strftime('%d-%m-%Y')}.\n\n"
                f"To avoid any interruption in your fitness routine, please renew your membership before it expires.\n\n"
                f"Thank you for being a valued member!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"{gym_name()}"
            )
        else:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"Thank you for being a member at {gym_name()}.\n\n"
                f"Your current {plan} expires on {membership_end_date.strftime('%d-%m-%Y')} ({days_left} days remaining).\n\n"
                f"We appreciate your continued support and commitment to your fitness journey!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"{gym_name()}"
            )
    else:
        message = (
            f"Hello {name},\n\n"
            f"Thank you for your interest in {gym_name()}.\n\n"
            f"We'd like to help you set up your membership. Please visit us to discuss fitness plans that suit your needs.\n\n"
            f"Note: If you have already completed your membership setup, please kindly ignore this message.\n\n"
            f"{gym_name()}"
        )

    try:
        url = f"https://web.whatsapp.com/send/?phone={phone}&text={quote(message)}"
        return url
    except Exception:
        return "javascript:alert('Error generating WhatsApp link. Try direct messaging.');"

def get_whatsapp_reminder_link(member):
    """Generate WhatsApp reminder link for a member (uses latest GP membership)."""
    # Require phone on member
    if not getattr(member, 'phone', None):
        return "javascript:alert('No phone number available for this member. Please add a valid 10-digit phone number.');"

    phone = re.sub(r'\D', '', str(member.phone))
    if len(phone) == 10:
        phone = '91' + phone
    if len(phone) != 12 or not phone.startswith('91'):
        return "javascript:alert('Invalid phone number format. Please update with a valid 10-digit Indian phone number.');"

    today = timezone.now().date()
    name = member.name or 'Member'

    # Use prefetched memberships (.all()); .filter() would bypass the cache.
    latest_gp = None
    for m in member.memberships.all():
        if m.membership_type != 'Gym':
            continue
        if latest_gp is None or (m.end_date or m.start_date) > (latest_gp.end_date or latest_gp.start_date):
            latest_gp = m
    if latest_gp:
        # Build a duration-based label like the UI (e.g., "1 Month", "3 Days")
        try:
            start = getattr(latest_gp, 'start_date', None)
            end = getattr(latest_gp, 'end_date', None)
            duration_text = None
            if start and end:
                days = (end - start).days
                if days <= 1:
                    duration_text = '1 Day'
                # Only show days when membership is around 15-20 days
                elif 15 <= days <= 20:
                    duration_text = f'{days} Days'
                else:
                    # Calculate exact months by comparing year and month directly
                    year_diff = end.year - start.year
                    month_diff = end.month - start.month
                    day_diff = end.day - start.day
                    
                    # Total months from year and month difference
                    total_months = year_diff * 12 + month_diff
                    
                    # If the end day is before the start day, we haven't completed the month yet
                    if day_diff < 0:
                        total_months -= 1
                    
                    # Ensure we have at least 1 month if days >= 28 (approximately a month)
                    if total_months <= 0 and days >= 28:
                        total_months = 1
                    
                    # Handle edge cases
                    if total_months == 0:
                        # Less than a month but not in 15-20 day range
                        if days < 15:
                            duration_text = f'{days} Days'
                        else:
                            duration_text = '1 Month'
                    elif total_months == 1:
                        duration_text = '1 Month'
                    else:
                        duration_text = f'{total_months} Months'
            # Fallback to plan if dates missing
            if not duration_text:
                duration_text = latest_gp.plan or 'membership'
        except Exception:
            duration_text = latest_gp.plan or 'membership'
        # Ensure label ends with 'membership' for clarity
        if not duration_text.lower().endswith('membership') and duration_text not in ['Annual', 'Quarterly']:
            plan = f"{duration_text} membership"
        else:
            plan = duration_text
        membership_end_date = latest_gp.end_date
    else:
        plan = 'membership'
        membership_end_date = None

    if membership_end_date:
        if membership_end_date < today:
            days_expired = (today - membership_end_date).days
            message = (
                f"Hello {name},\n\n"
                f"Your {plan} at {gym_name()} expired {days_expired} days ago on {membership_end_date.strftime('%d-%m-%Y')}.\n\n"
                f"We miss you at the gym! Please visit us soon to renew your membership and continue your fitness journey.\n\n"
                f"Contact us for special renewal offers.\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Thank you,\n{gym_name()}"
            )
        elif (membership_end_date - today).days <= 7:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"This is a friendly reminder that your {plan} at {gym_name()} expires in {days_left} days on {membership_end_date.strftime('%d-%m-%Y')}.\n\n"
                f"To avoid any interruption in your fitness routine, please renew your membership before it expires.\n\n"
                f"Thank you for being a valued member!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"{gym_name()}"
            )
        else:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"Thank you for being a member at {gym_name()}.\n\n"
                f"Your current {plan} expires on {membership_end_date.strftime('%d-%m-%Y')} ({days_left} days remaining).\n\n"
                f"We appreciate your continued support and commitment to your fitness journey!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"{gym_name()}"
            )
    else:
        message = (
            f"Hello {name},\n\n"
            f"Thank you for your interest in {gym_name()}.\n\n"
            f"We'd like to help you set up your membership. Please visit us to discuss fitness plans that suit your needs.\n\n"
            f"Note: If you have already completed your membership setup, please kindly ignore this message.\n\n"
            f"{gym_name()}"
        )

    try:
        url = f"https://web.whatsapp.com/send/?phone={phone}&text={quote(message)}"
        return url
    except Exception:
        return "javascript:alert('Error generating WhatsApp link. Try direct messaging.');"

# New OTP Views for Excel Download (Single set of these views now)
@login_required(login_url='/admin/login/')
def request_otp_for_excel_download(request):
    from members.utils.owner_export import is_gym_owner_exporter

    if not is_gym_owner_exporter(request.user):
        raise PermissionDenied("Only gym owners can download member data.")
    from members.utils.owner_notifications import OTP_BELL_COPY, PURPOSE_EXCEL, issue_owner_otp

    try:
        otp = issue_owner_otp(request=request, purpose=PURPOSE_EXCEL, actor=request.user)
    except Exception:
        messages.error(request, 'Could not create the OTP. Please try again in a moment.')
        return redirect('members:member_list')
    request.session['excel_otp'] = str(otp)
    request.session['excel_otp_time'] = timezone.now().isoformat()
    messages.info(request, OTP_BELL_COPY)
    return render(request, 'members/excel_otp_form.html')

@login_required(login_url='/admin/login/')
def verify_otp_and_download_excel(request):
    from members.utils.owner_export import is_gym_owner_exporter

    if not is_gym_owner_exporter(request.user):
        raise PermissionDenied("Only gym owners can download member data.")
    if request.method == 'POST':
        entered_otp = request.POST.get('otp')
        session_otp = request.session.get('excel_otp')
        otp_time_str = request.session.get('excel_otp_time')

        from members.utils.owner_notifications import PURPOSE_EXCEL, log_otp_outcome

        if not session_otp or not otp_time_str:
            messages.error(request, 'OTP not found or session expired. Please request a new OTP.')
            return redirect('members:download_excel') # URL name for request_otp_for_excel_download

        try:
            # Ensure timezone.datetime.fromisoformat is used if otp_time_str is full ISO
            # For Django 5+, timezone.datetime is just datetime.datetime
            otp_time = timezone.datetime.fromisoformat(otp_time_str) # Uses timezone.datetime
        except ValueError:
            messages.error(request, 'Invalid OTP timestamp format. Please request a new OTP.')
            if 'excel_otp' in request.session: del request.session['excel_otp']
            if 'excel_otp_time' in request.session: del request.session['excel_otp_time']
            return redirect('members:download_excel')

        # from datetime import timedelta # Moved to top
        if timezone.now() - otp_time > timedelta(minutes=5):
            log_otp_outcome(request=request, purpose=PURPOSE_EXCEL, outcome='expired')
            messages.error(request, 'OTP expired. Please request a new OTP.')
            if 'excel_otp' in request.session: del request.session['excel_otp']
            if 'excel_otp_time' in request.session: del request.session['excel_otp_time']
            return redirect('members:download_excel')

        if entered_otp != session_otp:
            log_otp_outcome(request=request, purpose=PURPOSE_EXCEL, outcome='failed')
            messages.error(request, 'Invalid OTP. Please try again.')
            return render(request, 'members/excel_otp_form.html') # Re-render OTP form with error

        log_otp_outcome(request=request, purpose=PURPOSE_EXCEL, outcome='verified')
        request.session['excel_authorized'] = True
        # OTP for ZIP password is no longer stored here as it's hardcoded

        if 'excel_otp' in request.session: del request.session['excel_otp']
        if 'excel_otp_time' in request.session: del request.session['excel_otp_time']
        
        messages.success(request, 'OTP verified successfully. Please configure your Excel options.')
        return redirect('members:excel_options_form') # Redirect to the options form
    else:
        # If GET request, redirect to start OTP process
        return redirect('members:download_excel')

@login_required(login_url='/admin/login/')
def excel_options_form(request):
    if not request.session.get('excel_authorized', False):
        messages.error(request, 'OTP verification required before accessing Excel options.')
        return redirect('members:download_excel') # Start OTP flow
        
    return render(request, 'members/excel_options_form.html')

@login_required(login_url='/admin/login/')
def download_excel_with_options(request):
    from members.utils.owner_export import is_gym_owner_exporter

    if not is_gym_owner_exporter(request.user):
        raise PermissionDenied("Only gym owners can download member data.")
    if not request.session.get('excel_authorized', False):
        messages.error(request, 'OTP verification required before downloading Excel.')
        return redirect('members:download_excel')
    
    excel_password = getattr(settings, 'EXCEL_PASSWORD', None)
    if not excel_password:
        messages.error(request, 'Excel password is not configured. Please contact the administrator.')
        return redirect('members:excel_options_form')

    if request.method == 'POST':
        include_payment_info = request.POST.get('include_payment_info') in ['on', 'true', True]

        try:
            excel_buffer = members_utils.generate_excel_file(
                all_members=True,
                all_renewals=True,
                all_pps=True,
                all_payments=include_payment_info,
                include_payment_info_in_sheets=include_payment_info,
                all_plans=True,
                all_attendance=True,
            )
            excel_buffer.seek(0)
        except Exception as e:
            messages.error(request, 'Could not generate the Excel file. Please try again.')
            return redirect('members:excel_options_form')

        # Encrypt the Excel file using msoffcrypto
        encrypted_buffer = io.BytesIO()
        office_file = msoffcrypto.OfficeFile(excel_buffer)
        office_file.encrypt(excel_password, outfile=encrypted_buffer)
        encrypted_buffer.seek(0)

        from members.utils.http_download import mark_file_download

        response = HttpResponse(
            encrypted_buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        response['Content-Disposition'] = f'attachment; filename="gym_members_export_{timestamp}.xlsx"'
        mark_file_download(response, request)

        if 'excel_authorized' in request.session: del request.session['excel_authorized']
        
        return response
    else:
        messages.info(request, 'Please select your Excel options.')
        return redirect('members:excel_options_form')


# Remove the generate_excel_file function and helpers from here, now in utils.py

# ===== MEMBERSHIP SUSPENSION AND TRANSFER VIEWS =====

@login_required
def edit_membership(request, pk, membership_pk):
    """Edit a specific membership with overlap validation."""
    if not has_model_permission(request.user, 'MemberMembership', 'change'):
        raise PermissionDenied("You do not have permission to edit memberships.")
    
    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)
    
    if request.method == 'POST':
        form = EditMembershipForm(request.POST, instance=membership)
        if form.is_valid():
            # Capture data before update
            before_data = {
                'plan': membership.plan,
                'start_date': membership.start_date.isoformat() if membership.start_date else None,
                'end_date': membership.end_date.isoformat() if membership.end_date else None,
                'notes': membership.notes,
            }
            
            # Save the updated membership
            membership = form.save()
            # Keep status + door schedule in sync with edited dates.
            membership.refresh_status(save=True)
            try:
                from members.models import DeviceCommandLog, GymProfileSettings
                from members.utils.device_access import queue_device_command
                from members.utils.scheduled_blocks import schedule_block_for_membership
                from django.utils import timezone as dj_tz

                schedule_block_for_membership(membership)
                _gym = GymProfileSettings.load()
                member.refresh_from_db(fields=['is_device_blocked'])
                today = dj_tz.localdate()
                if (
                    _gym.allow_push_fingerprint
                    and _gym.auto_block_on_expiry
                    and membership.end_date
                    and membership.end_date < today
                    and membership.status == membership.STATUS_EXPIRED
                    and not member.is_device_blocked
                    and member.terminal_pin
                ):
                    queue_device_command(
                        member,
                        action=DeviceCommandLog.ACTION_BLOCK,
                        requested_by=request.user,
                        detail='auto: membership end date edited into the past',
                    )
                elif (
                    _gym.allow_push_fingerprint
                    and membership.status == membership.STATUS_ACTIVE
                    and membership.start_date
                    and membership.end_date
                    and membership.start_date <= today <= membership.end_date
                    and member.is_device_blocked
                    and member.terminal_pin
                ):
                    queue_device_command(
                        member,
                        action=DeviceCommandLog.ACTION_UNBLOCK,
                        requested_by=request.user,
                        detail='auto: membership dates edited back to active',
                    )
            except Exception:
                logging.getLogger(__name__).exception(
                    'edit-membership device sync failed member=%s membership=%s',
                    member.pk,
                    membership.pk,
                )

            # Handle payment update if provided — always prefer the period-linked payment
            # so editing dates does not create duplicate payments.
            amount = form.cleaned_data.get('amount')
            rem_amount = form.cleaned_data.get('rem_amount', 0) or 0
            payment_method = form.cleaned_data.get('payment_method')
            transaction_id = form.cleaned_data.get('transaction_id')
            
            if amount is not None:
                payment_type = 'GYM' if membership.program_type == 'GP' else 'PP'
                from members.templatetags.payment_tags import latest_sale_payment_for_period

                # Update the latest sale/upgrade — never rewrite the original bill
                # after an upgrade created a newer payment on the same period.
                payment = latest_sale_payment_for_period(membership)
                
                if payment:
                    payment_changed = (
                        payment.amount != amount
                        or (payment.rem_amount or 0) != rem_amount
                        or payment.payment_method != (payment_method or payment.payment_method)
                        or (payment.transaction_id or '') != (transaction_id or '')
                    )
                    if payment_changed:
                        old_amount = payment.amount
                        payment.amount = amount
                        payment.rem_amount = rem_amount
                        if payment_method:
                            payment.payment_method = payment_method
                        payment.transaction_id = transaction_id or ''
                        payment.save()
                        messages.success(request, f"Payment updated: ₹{old_amount} → ₹{amount}")
                else:
                    PaymentHistory.objects.create(
                        member=member,
                        period=membership,
                        payment_date=membership.start_date,
                        amount=amount,
                        rem_amount=rem_amount,
                        payment_method=payment_method or 'CASH',
                        transaction_id=transaction_id or '',
                        payment_type=payment_type,
                        notes=f'Payment for {membership.membership_type} membership ({membership.plan})',
                        created_by=request.user,
                    )
                    messages.success(request, f"Payment created: ₹{amount}")
            
            # Capture data after update
            after_data = {
                'plan': membership.plan,
                'start_date': membership.start_date.isoformat() if membership.start_date else None,
                'end_date': membership.end_date.isoformat() if membership.end_date else None,
                'notes': membership.notes,
            }
            
            # Log the update
            log_audit(
                model_name='MemberMembership',
                object_id=membership.pk,
                action='UPDATE',
                before_data=before_data,
                after_data=after_data,
                user=request.user,
                request=request,
                reason=f'Membership dates/plan updated for {member.name}'
            )
            
            # Log activity with detailed changes
            changes = []
            if before_data.get('plan') != after_data.get('plan'):
                changes.append(f"Plan: {before_data.get('plan')} → {after_data.get('plan')}")
            if before_data.get('start_date') != after_data.get('start_date'):
                old_start = before_data.get('start_date', '').split('T')[0] if before_data.get('start_date') else 'N/A'
                new_start = after_data.get('start_date', '').split('T')[0] if after_data.get('start_date') else 'N/A'
                changes.append(f"Start Date: {old_start} → {new_start}")
            if before_data.get('end_date') != after_data.get('end_date'):
                old_end = before_data.get('end_date', '').split('T')[0] if before_data.get('end_date') else 'N/A'
                new_end = after_data.get('end_date', '').split('T')[0] if after_data.get('end_date') else 'N/A'
                changes.append(f"End Date: {old_end} → {new_end}")
            if before_data.get('notes') != after_data.get('notes'):
                changes.append(f"Notes updated")
            
            change_summary = ", ".join(changes) if changes else "No changes detected"
            
            if changes:
                log_activity(
                    user=request.user,
                    action='Membership Updated',
                    description=f'Updated {membership.membership_type} membership for {member.name} ({membership.plan}): {change_summary}',
                    request=request
                )
            
            messages.success(request, f"Membership updated successfully for {member.name}.")
            return redirect('members:member_detail', pk=pk)
    else:
        form = EditMembershipForm(instance=membership)
    
    from members.utils.gym_config import gym_config_allows
    can_addon = bool(
        has_model_permission(request.user, 'MemberMembership', 'addon')
        and gym_config_allows(request.user, 'allow_addon_days')
        and not membership.transferred_to_id
        and membership.get_status() not in ('Expired - Transferred', 'Unknown')
    )
    return render(request, 'members/edit_membership.html', {
        'form': form,
        'member': member,
        'membership': membership,
        'can_addon_days': can_addon,
        'current_addon_days': int(membership.add_on_days or 0),
    })

# ===== MEMBERSHIP MANAGEMENT VIEWS =====

@login_required
def convert_membership(request, pk, membership_pk):
    """Convert a membership between GP and PP."""
    if not has_model_permission(request.user, 'MemberMembership', 'convert'):
        raise PermissionDenied("You do not have permission to convert memberships.")
    
    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)
    
    if request.method == 'POST':
        # Capture data before conversion
        before_data = {
            'membership_type': membership.membership_type,
            'program_type': membership.program_type,
        }
        
        # Get all payments linked to this membership (period or invoice line)
        from members.utils.combined_programme import (
            membership_has_other_programme_lines,
            payments_linked_to_membership,
        )
        linked_payments = payments_linked_to_membership(membership)
        payment_count = linked_payments.count()
        
        # Convert membership
        if membership.membership_type == 'Gym' or membership.program_type == 'GP':
            # Convert from GP to PP
            membership.membership_type = 'Personal Programme'
            membership.program_type = 'PP'
            new_payment_type = 'PP'
            conversion_message = 'GP to PP'
        else:
            # Convert from PP to GP
            membership.membership_type = 'Gym'
            membership.program_type = 'GP'
            new_payment_type = 'GYM'
            conversion_message = 'PP to GP'
        
        membership.save()
        
        # Update payments that belong only to this membership.
        # Combined bills keep their original payment type and the other plan line.
        converted_payments = 0
        if payment_count > 0:
            for payment in linked_payments:
                if membership_has_other_programme_lines(payment, membership):
                    payment.invoice_lines.filter(period=membership).update(
                        program_type=membership.program_type,
                        program_label=(
                            'Personal Programme (PP)'
                            if membership.program_type == 'PP'
                            else 'General Programme (GP)'
                        ),
                    )
                    continue
                payment.payment_type = new_payment_type
                payment.save(update_fields=['payment_type'])
                converted_payments += 1
                refunds = PaymentHistory.objects.filter(refers_to=payment)
                if refunds.exists():
                    refunds.update(payment_type=new_payment_type)
            payment_count = converted_payments
        
        # Log the conversion
        log_audit(
            model_name='MemberMembership',
            object_id=membership.pk,
            action='UPDATE',
            before_data=before_data,
            after_data={
                'membership_type': membership.membership_type,
                'program_type': membership.program_type,
            },
            user=request.user,
            request=request,
            reason=f'Membership converted from {conversion_message}'
        )
        
        # Log activity
        membership_details = f"{membership.plan} membership ({membership.start_date.strftime('%d-%m-%Y')} to {membership.end_date.strftime('%d-%m-%Y')})"
        payment_info = f" and updated {payment_count} linked payment record(s)" if payment_count > 0 else ""
        log_activity(
            user=request.user,
            action='Membership Converted',
            description=f'Converted {membership_details} for {member.name} from {conversion_message}{payment_info}',
            request=request
        )
        if payment_count > 0:
            messages.success(request, f"Membership converted successfully from {conversion_message}. {payment_count} linked payment(s) updated.")
        else:
            messages.success(request, f"Membership converted successfully from {conversion_message}.")
        return redirect('members:member_detail', pk=pk)
    
    # For GET request, show confirmation page
    return render(request, 'members/membership_convert_confirm.html', {
        'member': member,
        'membership': membership,
        'target_type': 'PP' if (membership.membership_type == 'Gym' or membership.program_type == 'GP') else 'GP',
        'target_membership_type': 'Personal Programme' if (membership.membership_type == 'Gym' or membership.program_type == 'GP') else 'Gym',
    })

@login_required
def transfer_membership(request, pk, membership_pk):
    """Transfer a membership from one member to another (optional transfer fee + invoice)."""
    from members.utils.member_create import next_invoice_number

    if not has_model_permission(request.user, 'MemberMembership', 'transfer'):
        raise PermissionDenied("You do not have permission to transfer memberships.")
    from members.utils.gym_config import gym_config_allows
    if not gym_config_allows(request.user, 'allow_transfer_membership'):
        raise PermissionDenied("Membership transfers are disabled by your gym configuration.")

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)

    # Check if already transferred
    if membership.transferred_to is not None:
        messages.error(request, "This membership has already been transferred.")
        return redirect('members:member_detail', pk=pk)
    
    if request.method == 'POST':
        form = TransferMembershipForm(request.POST, source_member=member, source_membership=membership)
        if form.is_valid():
            target_member = form.cleaned_data['target_member']
            start_date = form.cleaned_data['start_date']
            end_date = form.cleaned_data['end_date']
            fee_amount = form.cleaned_data.get('fee_amount') or Decimal('0')
            apply_taxes = False
            generate_invoice = bool(form.cleaned_data.get('generate_invoice')) and fee_amount > 0
            fee_notes = (form.cleaned_data.get('notes') or '').strip()
            
            # Capture data before transfer for audit
            before_data = {
                'member': member.name,
                'member_id': member.pk,
                'plan': membership.plan,
                'start_date': membership.start_date.isoformat() if membership.start_date else None,
                'end_date': membership.end_date.isoformat() if membership.end_date else None,
                'membership_type': membership.membership_type,
                'program_type': membership.program_type,
            }
            
            # Mark original membership as transferred
            membership.transferred_to = target_member
            membership.transferred_at = timezone.now()
            membership.transferred_by = request.user
            membership.save()
            
            trainer = form.cleaned_data.get('trainer')
            # Create new membership for target member (preserve package when present)
            new_membership = MemberMembership.objects.create(
                member=target_member,
                membership_type=membership.membership_type,
                plan=membership.plan,
                program_type=membership.program_type,
                package=membership.package,
                start_date=start_date,
                end_date=end_date,
                notes=f"Transferred from {member.name} (Reg No: {member.reg_no})",
                transferred_from=member,
                transferred_at=timezone.now(),
                transferred_by=request.user,
                trainer=trainer,
                assigned_trainer=trainer,
            )
            
            # Transfer linked payments to the new membership
            from members.models import PaymentInvoiceLine
            from members.utils.combined_programme import (
                membership_has_other_programme_lines,
                payments_linked_to_membership,
                remaining_period_on_payment,
            )
            linked_payments = list(payments_linked_to_membership(membership))
            payment_ids = []
            payment_count = 0
            
            if linked_payments:
                for payment in linked_payments:
                    if membership_has_other_programme_lines(payment, membership):
                        # Shared bill: keep the payment with the member who paid.
                        PaymentInvoiceLine.objects.filter(
                            payment=payment, period=membership,
                        ).update(period_id=new_membership.pk)
                        if payment.period_id == membership.pk:
                            remaining = remaining_period_on_payment(payment, membership)
                            if remaining is not None:
                                payment.period = remaining
                                payment.save(update_fields=['period'])
                        payment_count += 1
                        continue
                    payment.period = new_membership
                    payment.member = target_member
                    payment.save(update_fields=['period', 'member'])
                    PaymentInvoiceLine.objects.filter(payment=payment).update(
                        period_id=new_membership.pk,
                    )
                    payment_ids.append(payment.pk)
                    payment_count += 1
                    refunds = PaymentHistory.objects.filter(refers_to_id=payment.pk)
                    if refunds.exists():
                        refunds.update(member=target_member)

            fee_payment = None
            if fee_amount > 0:
                cgst = sgst = None
                from members.utils.client_notes import staff_or_auto, transfer_fee_comment

                note_line = transfer_fee_comment(
                    from_name=member.name,
                    to_name=target_member.name,
                )
                fee_payment = PaymentHistory(
                    member=target_member,
                    period=new_membership,
                    payment_date=timezone.localdate(),
                    invoice_date=timezone.localdate(),
                    amount=fee_amount,
                    rem_amount=Decimal('0'),
                    payment_type='TRANSFER',
                    payment_method=form.cleaned_data.get('payment_method') or 'CASH',
                    apply_taxes=False,
                    generate_invoice=generate_invoice,
                    invoice_number=next_invoice_number() if generate_invoice else '',
                    cgst_amount=cgst,
                    sgst_amount=sgst,
                    notes=staff_or_auto(fee_notes, note_line),
                    created_by=request.user,
                )
                fee_payment.save()
                try:
                    from members.utils.invoice_lines import create_invoice_lines, line_spec_for_fee

                    create_invoice_lines(
                        fee_payment,
                        [line_spec_for_fee(payment=fee_payment, label='Transfer fee')],
                    )
                except Exception:
                    pass
            
            # Log audit for original membership
            log_audit(
                model_name='MemberMembership',
                object_id=membership.pk,
                action='UPDATE',
                user=request.user,
                before_data=before_data,
                after_data={
                    'transferred_to': target_member.name,
                    'transferred_to_id': target_member.pk,
                    'transferred_at': membership.transferred_at.isoformat(),
                    'transferred_by': request.user.username,
                    'transfer_fee': str(fee_amount),
                    'fee_payment_id': fee_payment.pk if fee_payment else None,
                    'fee_invoice_number': (
                        fee_payment.invoice_number if fee_payment else ''
                    ),
                },
                request=request
            )
            
            # Log audit for new membership
            log_audit(
                model_name='MemberMembership',
                object_id=new_membership.pk,
                action='CREATE',
                user=request.user,
                before_data=None,
                after_data={
                    'member': target_member.name,
                    'member_id': target_member.pk,
                    'plan': new_membership.plan,
                    'start_date': new_membership.start_date.isoformat() if new_membership.start_date else None,
                    'end_date': new_membership.end_date.isoformat() if new_membership.end_date else None,
                    'membership_type': new_membership.membership_type,
                    'program_type': new_membership.program_type,
                    'transferred_from': member.name,
                    'transferred_from_id': member.pk,
                },
                request=request
            )
            
            # Log activity
            membership_details = f"{membership.get_plan_display()} {membership.get_program_type_display()}"
            payment_info = f" ({payment_count} payment(s) moved)" if payment_count > 0 else ""
            fee_info = f"; transfer fee ₹{fee_amount}" if fee_amount > 0 else ""
            fee_inv = (
                f" [bill {fee_payment.invoice_number}]"
                if fee_payment and fee_payment.invoice_number
                else ""
            )
            log_activity(
                user=request.user,
                action='Membership Transferred',
                description=(
                    f'Transferred {membership_details} from {member.name} (Reg No: {member.reg_no}) '
                    f'to {target_member.name} (Reg No: {target_member.reg_no}) '
                    f'for period {start_date.strftime("%d-%m-%Y") if hasattr(start_date, "strftime") else start_date} '
                    f'to {end_date.strftime("%d-%m-%Y") if hasattr(end_date, "strftime") else end_date}'
                    f'{payment_info}{fee_info}{fee_inv}'
                ),
                request=request,
                additional_data={
                    'source_membership_id': membership.pk,
                    'new_membership_id': new_membership.pk,
                    'fee_payment_id': fee_payment.pk if fee_payment else None,
                    'fee_invoice_number': (
                        fee_payment.invoice_number if fee_payment else ''
                    ),
                },
            )
            
            # Device hooks: enroll target, delete source; schedule expiry block for new period
            try:
                from members.models import DeviceCommandLog, GymProfileSettings
                from members.utils.device_access import queue_device_command
                from members.utils.scheduled_blocks import cancel_scheduled_blocks, schedule_block_for_membership
                _gym = GymProfileSettings.load()
                if _gym.allow_push_fingerprint and _gym.auto_enroll_on_transfer:
                    if target_member.terminal_pin:
                        queue_device_command(
                            target_member,
                            action=DeviceCommandLog.ACTION_ENROLL,
                            requested_by=request.user,
                            detail=f'auto: membership transferred from {member.name}',
                        )
                    from members.utils.combined_programme import (
                        covering_membership,
                        member_has_active_programme,
                    )
                    source_still_active = member_has_active_programme(member)
                    if member.terminal_pin and not source_still_active:
                        queue_device_command(
                            member,
                            action=DeviceCommandLog.ACTION_DELETE,
                            requested_by=request.user,
                            detail=f'auto: membership transferred to {target_member.name}',
                        )
                # Cancel source member's scheduled block; schedule remaining / target
                cancel_scheduled_blocks(member, reason='membership transferred out')
                remaining = covering_membership(member)
                if remaining is not None:
                    schedule_block_for_membership(remaining)
                schedule_block_for_membership(new_membership)
            except Exception:
                pass  # Never block transfer on device errors

            if fee_amount > 0:
                messages.success(
                    request,
                    f"Membership transferred to {target_member.name}. "
                    f"Transfer fee ₹{fee_amount} recorded"
                    + (f"; {payment_count} linked payment(s) moved." if payment_count else "."),
                )
            elif payment_count > 0:
                messages.success(
                    request,
                    f"Membership transferred successfully. {payment_count} linked payment(s) "
                    f"transferred to {target_member.name}.",
                )
            else:
                messages.success(request, f"Membership transferred successfully to {target_member.name}.")

            if fee_payment and generate_invoice and fee_payment.pk:
                return redirect(
                    'members:generate_invoice',
                    pk=target_member.pk,
                    payment_pk=fee_payment.pk,
                )
            return redirect('members:member_detail', pk=pk)
    else:
        initial = {}
        if membership.start_date:
            initial['start_date'] = membership.start_date
        if membership.end_date:
            initial['end_date'] = membership.end_date
        form = TransferMembershipForm(
            initial=initial,
            source_member=member,
            source_membership=membership,
        )

    quick_member_form = TransferQuickMemberForm()
    return render(request, 'members/membership_transfer_form.html', {
        'member': member,
        'membership': membership,
        'form': form,
        'quick_member_form': quick_member_form,
        'transfer_quick_member_url': reverse(
            'members:transfer_quick_add_member',
            kwargs={'pk': member.pk, 'membership_pk': membership.pk},
        ),
    })


@login_required
@require_POST
def transfer_quick_add_member(request, pk, membership_pk):
    """Create a minimal member from Transfer Plan and return JSON for Transfer To."""
    if not has_model_permission(request.user, 'Member', 'add'):
        return JsonResponse({'ok': False, 'error': 'You do not have permission to add members.'}, status=403)
    if not has_model_permission(request.user, 'MemberMembership', 'transfer'):
        return JsonResponse(
            {'ok': False, 'error': 'You do not have permission to transfer memberships.'},
            status=403,
        )

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)
    if membership.transferred_to_id:
        return JsonResponse({'ok': False, 'error': 'This membership has already been transferred.'}, status=400)

    form = TransferQuickMemberForm(request.POST)
    if not form.is_valid():
        errors = {
            field: [str(e) for e in errs]
            for field, errs in form.errors.items()
        }
        return JsonResponse({'ok': False, 'errors': errors}, status=400)

    from members.utils.member_create import allocate_reg_no

    cleaned = form.cleaned_data
    series = cleaned.get('reg_no_series') or 'A'
    reg_no = allocate_reg_no(series)
    full_name = cleaned['name']
    parts = full_name.split(None, 1)
    first_name = parts[0] if parts else full_name
    last_name = parts[1] if len(parts) > 1 else ''

    new_member = Member(
        reg_no=reg_no,
        name=full_name,
        first_name=first_name,
        last_name=last_name,
        phone=cleaned['phone'],
        gender=cleaned.get('gender') or None,
    )
    new_member.save()

    log_audit(
        model_name='Member',
        object_id=new_member.pk,
        action='CREATE',
        user=request.user,
        before_data=None,
        after_data={
            'name': new_member.name,
            'reg_no': new_member.reg_no,
            'source': 'transfer_quick_add',
            'transfer_source_member_id': member.pk,
            'transfer_source_membership_id': membership.pk,
        },
        request=request,
    )
    log_activity(
        user=request.user,
        action='Member Created (Transfer)',
        description=(
            f'Created {new_member.name} (Reg {new_member.reg_no}) from Transfer Plan '
            f'for source membership {membership.pk}'
        ),
        request=request,
        additional_data={
            'member_id': new_member.pk,
            'source_membership_id': membership.pk,
        },
    )

    label = f'{new_member.name} (Reg No: {new_member.reg_no})'
    return JsonResponse({
        'ok': True,
        'id': new_member.pk,
        'label': label,
        'reg_no': new_member.reg_no,
        'name': new_member.name,
    })


@login_required
def upgrade_membership(request, pk, membership_pk):
    """Upgrade an active membership to another package (credit remaining paid value)."""
    if not has_model_permission(request.user, 'MemberMembership', 'upgrade'):
        raise PermissionDenied('You do not have permission to upgrade memberships.')
    from members.utils.gym_config import gym_config_allows
    if not gym_config_allows(request.user, 'allow_upgrade_membership'):
        raise PermissionDenied("Membership upgrades are disabled by your gym configuration.")

    from members.membership_upgrade import (
        apply_package_to_membership,
        upgrade_credit,
        upgrade_due,
    )
    from members.utils.member_create import next_invoice_number

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)

    if membership.transferred_to_id:
        messages.error(request, 'Transferred memberships cannot be upgraded.')
        return redirect('members:member_detail', pk=pk)
    status = membership.get_status()
    if status in ('Expired', 'Expired - Transferred', 'Unknown'):
        messages.error(request, 'Only active (or frozen) memberships can be upgraded.')
        return redirect('members:member_detail', pk=pk)

    credit = upgrade_credit(membership)

    if request.method == 'POST':
        form = UpgradeMembershipForm(
            request.POST, request.FILES, membership=membership, credit=credit, member=member,
            user=request.user,
        )
        if form.is_valid():
            from members.sale_profile import apply_member_sale_profile
            apply_member_sale_profile(member, form.cleaned_data, request.FILES)

            if not has_model_permission(request.user, 'PaymentHistory', 'discount'):
                _strip_payment_discount(request, form.cleaned_data, form=form)

            package = form.cleaned_data['package']
            selected_price = package.rack_rate or Decimal('0')
            discount = form.cleaned_data.get('discount_amount') or Decimal('0')
            surcharge = form.cleaned_data.get('surcharge_amount') or Decimal('0')
            grace_days = int(form.cleaned_data.get('grace_days') or 0)
            due = upgrade_due(
                selected_price, credit, discount=discount, surcharge=surcharge
            )
            amount_paid = form.cleaned_data['amount_paid'] or Decimal('0')
            rem_amount = form.cleaned_data.get('rem_amount') or Decimal('0')
            apply_taxes = False
            generate_invoice = bool(form.cleaned_data.get('generate_invoice'))
            pay_date = form.cleaned_data.get('payment_date') or timezone.localdate()
            inv_date = form.cleaned_data.get('invoice_date') or pay_date
            notes = (form.cleaned_data.get('notes') or '').strip()

            before_data = {
                'package': membership.package.name if membership.package_id else membership.plan,
                'plan': membership.plan,
                'end_date': membership.end_date.isoformat() if membership.end_date else None,
                'credit': str(credit),
            }
            change = apply_package_to_membership(
                membership, package, grace_days=grace_days
            )
            from members.utils.client_notes import (
                staff_or_auto,
                upgrade_membership_remark,
                upgrade_payment_comment,
            )

            # Invoice + Remark stay readable; audit/activity keep the breakdown.
            remark_line = upgrade_membership_remark(package=package)
            membership.notes = ((membership.notes or '').strip() + '\n' + remark_line).strip()
            membership.save()

            cgst = sgst = None
            payment_comment = staff_or_auto(
                notes,
                upgrade_payment_comment(package=package, credit=credit),
            )

            payment = PaymentHistory(
                member=member,
                period=membership,
                payment_date=pay_date,
                invoice_date=inv_date,
                amount=amount_paid,
                rem_amount=rem_amount,
                rem_amount_due_date=form.cleaned_data.get('rem_amount_due_date'),
                payment_type='UPGRADE',
                payment_method=form.cleaned_data.get('payment_method') or 'OTHER',
                transaction_id=(form.cleaned_data.get('transaction_id') or '').strip(),
                bank_name=(form.cleaned_data.get('bank_name') or '').strip(),
                cheque_number=(form.cleaned_data.get('cheque_number') or '').strip(),
                approve_code=(form.cleaned_data.get('approve_code') or '').strip(),
                card_type=(form.cleaned_data.get('card_type') or '').strip(),
                upi_or_ref=(form.cleaned_data.get('upi_or_ref') or '').strip(),
                apply_taxes=False,
                generate_invoice=generate_invoice,
                invoice_number=next_invoice_number() if generate_invoice else '',
                cgst_amount=cgst,
                sgst_amount=sgst,
                discount_amount=discount if discount else None,
                surcharge_amount=surcharge if surcharge else None,
                notes=payment_comment,
                created_by=request.user,
            )
            upgrade_coupon = getattr(form, '_resolved_coupon', None)
            upgrade_discount = getattr(form, '_coupon_discount', None)
            if upgrade_coupon and upgrade_discount is not None:
                from members.utils.coupons import stamp_payment_coupon
                stamp_payment_coupon(payment, upgrade_coupon, upgrade_discount)
            payment.save()
            from members.utils.invoice_lines import create_invoice_lines, line_spec_from_period
            from members.utils.package_pricing import package_list_price
            # Line amount = package rack (list); cash paid stays on PaymentHistory.amount.
            line_amount = package_list_price(package)
            if line_amount <= 0:
                line_amount = amount_paid
            create_invoice_lines(
                payment,
                [
                    line_spec_from_period(
                        period=membership,
                        amount=line_amount,
                        package=package,
                        line_no=1,
                    )
                ],
            )
            if has_model_permission(request.user, 'PaymentHistory', 'split_payment'):
                from members.utils.payment_splits import parse_splits, save_splits, SplitValidationError
                try:
                    splits = parse_splits(request.POST, total=payment.amount)
                    if splits:
                        save_splits(payment, splits)
                except SplitValidationError:
                    pass
            try:
                from members.utils.scheduled_blocks import sync_payment_due_device_access
                sync_payment_due_device_access(payment, requested_by=request.user)
            except Exception:
                pass

            from members.utils.reg_no_reassign import maybe_reissue_from_sale_form

            maybe_reissue_from_sale_form(
                member,
                cleaned_data=form.cleaned_data,
                actor=request.user,
                source='upgrade',
                payment=payment,
                request=request,
            )
            member.refresh_from_db(fields=['reg_no'])

            log_audit(
                model_name='MemberMembership',
                object_id=membership.pk,
                action='UPDATE',
                user=request.user,
                before_data=before_data,
                after_data={
                    **change['after'],
                    'upgrade_due': str(due),
                    'discount': str(discount),
                    'surcharge': str(surcharge),
                    'grace_days': grace_days,
                    'amount_paid': str(amount_paid),
                    'payment_id': payment.pk,
                },
                request=request,
            )
            log_activity(
                user=request.user,
                action='Membership Upgraded',
                description=(
                    f'Upgraded {member.name} membership to {package.name} '
                    f'(credit ₹{credit}, discount ₹{discount}, surcharge ₹{surcharge}, '
                    f'paid ₹{amount_paid}, rem ₹{rem_amount}, +{grace_days} days)'
                ),
                request=request,
            )
            try:
                from members.utils.device_access import schedule_reader_sync_after_sale

                schedule_reader_sync_after_sale(
                    member,
                    membership=membership,
                    payment=payment,
                    requested_by=request.user,
                    detail='auto: membership upgraded — push to reader',
                    enroll_mode='renewal',
                )
            except Exception:
                pass
            try:
                from members.utils.member_notify import schedule_notify_after_sale

                schedule_notify_after_sale(
                    member,
                    kind='upgrade',
                    membership=membership,
                    payment=payment,
                )
            except Exception:
                pass
            messages.success(
                request,
                f'Membership upgraded to {package.name}. '
                f'Credit ₹{credit}; payable was ₹{due}; recorded ₹{amount_paid}.',
            )
            if generate_invoice and payment.pk:
                return redirect('members:generate_invoice', pk=member.pk, payment_pk=payment.pk)
            return redirect('members:member_detail', pk=pk)
    else:
        form = UpgradeMembershipForm(membership=membership, credit=credit, member=member, user=request.user)

    from members.registration_views import _mode_extras_json, _sale_sheet_catalog
    from members.sale_ui import upgrade_sale_copy

    package_meta = {
        str(p.pk): {
            'base_rate': str(p.base_rate or '0'),
            'rack_rate': str(p.rack_rate or '0'),
            'label': f'{p.name} ({p.get_duration_display_label()})',
            'category': p.category,
            'grace_days': int(getattr(p, 'upgrade_grace_days', 0) or 0),
        }
        for p in form.fields['package'].queryset
    }
    selected_pkg = form.data.get('package') if form.is_bound else (
        form['package'].value() if 'package' in form.fields else None
    )
    catalog = _sale_sheet_catalog(request.user)
    allowed_ids = {p.pk for p in form.fields['package'].queryset}
    plan_tabs = []
    for tab in catalog.get('plan_tabs') or []:
        pkgs = [p for p in tab.get('packages') or [] if p.pk in allowed_ids]
        plan_tabs.append({**tab, 'packages': pkgs})

    from members.utils.reg_no_reassign import can_change_member_reg_no

    return render(request, 'members/membership_upgrade_form.html', {
        'member': member,
        'membership': membership,
        'form': form,
        'credit': credit,
        'paid_total': None,
        'can_apply_discount': has_model_permission(request.user, 'PaymentHistory', 'discount'),
        'can_split': has_model_permission(request.user, 'PaymentHistory', 'split_payment'),
        'can_change_member_reg_no': can_change_member_reg_no(request.user),
        'package_meta_json': json.dumps(package_meta),
        'sale_copy': upgrade_sale_copy(),
        'plan_tabs': plan_tabs,
        'payment_modes': catalog.get('payment_modes') or [],
        'mode_extras_json': _mode_extras_json(),
        'selected_package_id': selected_pkg,
    })


@login_required
def addon_membership_days(request, pk, membership_pk):
    """Add complimentary days/months to an existing membership (no payment)."""
    from members.membership_addon import apply_addon_days, remove_addon_days

    if not has_model_permission(request.user, 'MemberMembership', 'addon'):
        raise PermissionDenied('You do not have permission to add days to memberships.')
    from members.utils.gym_config import gym_config_allows
    if not gym_config_allows(request.user, 'allow_addon_days'):
        raise PermissionDenied('Add-on days are disabled by your gym configuration.')

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)

    if membership.transferred_to_id:
        messages.error(request, 'Transferred memberships cannot receive add-on days.')
        return redirect('members:member_detail', pk=pk)
    status = membership.get_status()
    # GymOWl still offers Add-On Days on past rows; only block transferred / unknown.
    if status in ('Expired - Transferred', 'Unknown'):
        messages.error(request, 'This membership cannot receive add-on days.')
        return redirect('members:member_detail', pk=pk)

    if request.method == 'POST' and request.POST.get('action') == 'remove':
        from members.membership_addon import imported_addon_baseline
        total = int(membership.add_on_days or 0)
        baseline = imported_addon_baseline(membership)
        removable = max(0, total - min(baseline, total))
        if removable <= 0:
            if baseline:
                messages.info(
                    request,
                    f'Only imported add-on days ({baseline}) remain — those are already '
                    f'part of the membership end date. Edit the end date if you need to change it.',
                )
            else:
                messages.info(request, 'No add-on days to remove on this membership.')
            return redirect('members:addon_membership_days', pk=pk, membership_pk=membership_pk)
        result = remove_addon_days(membership)
        log_audit(
            model_name='MemberMembership',
            object_id=membership.pk,
            action='UPDATE',
            user=request.user,
            before_data=result['before'],
            after_data=result['after'],
            request=request,
            reason='Remove add-on days',
        )
        log_activity(
            user=request.user,
            action='Membership Add-On Removed',
            description=(
                f'Removed {result["after"]["days_removed"]} add-on day(s) '
                f'from {member.name} membership #{membership.pk}'
            ),
            request=request,
        )
        kept = int(result['after'].get('add_on_days') or 0)
        kept_msg = f' Imported baseline {kept}d kept.' if kept else ''
        from members.utils.client_messages import format_display_date
        messages.success(
            request,
            f'Removed {result["after"]["days_removed"]} add-on day(s). '
            f'End date is now {format_display_date(membership.end_date)}.{kept_msg}',
        )
        return redirect('members:member_detail', pk=pk)

    if request.method == 'POST':
        form = AddonDaysForm(request.POST)
        if form.is_valid():
            quantity = form.cleaned_data['quantity']
            unit = form.cleaned_data['unit']
            remark = (form.cleaned_data.get('remark') or '').strip()
            # Validate overlap before mutate: compute prospective end
            old_end = membership.end_date
            if unit == 'months':
                trial_end = old_end + relativedelta(months=quantity)
            else:
                trial_end = old_end + timedelta(days=quantity)
            is_valid, error_message = MemberMembership.validate_membership_overlap(
                member=member,
                membership_type=membership.membership_type,
                program_type=membership.program_type,
                start_date=membership.start_date,
                end_date=trial_end,
                exclude_period_id=membership.pk,
            )
            if not is_valid:
                messages.error(request, error_message)
            else:
                result = apply_addon_days(membership, quantity, unit=unit, remark=remark)
                log_audit(
                    model_name='MemberMembership',
                    object_id=membership.pk,
                    action='UPDATE',
                    user=request.user,
                    before_data=result['before'],
                    after_data=result['after'],
                    request=request,
                    reason='Add-on days',
                )
                log_activity(
                    user=request.user,
                    action='Membership Add-On Days',
                    description=(
                        f'Added {result["after"]["label"]} to {member.name} '
                        f'membership #{membership.pk} '
                        f'(end → {membership.end_date.strftime("%d-%m-%Y")})'
                    ),
                    request=request,
                )
                from members.utils.client_messages import format_display_date
                messages.success(
                    request,
                    f'Added {result["after"]["label"]}. '
                    f'New end date: {format_display_date(membership.end_date)}. '
                    f'No payment recorded.',
                )
                return redirect('members:member_detail', pk=pk)
    else:
        form = AddonDaysForm(initial={'unit': 'days', 'quantity': 1})

    from members.membership_addon import imported_addon_baseline
    addon_by = (request.user.get_full_name() or '').strip() or request.user.get_username()
    current_addon = int(membership.add_on_days or 0)
    imported_baseline = imported_addon_baseline(membership)
    return render(request, 'members/membership_addon_days_form.html', {
        'member': member,
        'membership': membership,
        'form': form,
        'current_addon': current_addon,
        'imported_addon_baseline': imported_baseline,
        'removable_addon': max(0, current_addon - min(imported_baseline, current_addon)),
        'addon_by': addon_by,
    })


@login_required
def freeze_membership(request, pk, membership_pk):
    """Freeze (pause) a membership — GymOWl freeze parity."""
    from members.models import MembershipSettings
    from members.utils.membership_freeze import apply_freeze

    if not has_model_permission(request.user, 'MemberMembership', 'freeze'):
        raise PermissionDenied('You do not have permission to freeze memberships.')

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)
    settings = MembershipSettings.load()

    from members.utils.gym_config import gym_config_allows
    if not gym_config_allows(request.user, 'allow_freeze_membership'):
        messages.error(request, 'Freeze membership is disabled in Membership Settings.')
        return redirect('members:member_detail', pk=pk)
    if membership.transferred_to_id:
        messages.error(request, 'Cannot freeze a transferred membership.')
        return redirect('members:member_detail', pk=pk)
    if membership.is_suspended:
        messages.info(request, 'This membership is already frozen.')
        return redirect('members:unfreeze_membership', pk=pk, membership_pk=membership_pk)
    if membership.freeze_pending:
        messages.info(request, 'A freeze is already scheduled for this membership.')
        return redirect('members:member_detail', pk=pk)

    if request.method == 'POST':
        form = FreezeMembershipForm(
            request.POST, membership=membership, settings=settings
        )
        if form.is_valid():
            before = {
                'is_suspended': membership.is_suspended,
                'end_date': membership.end_date.isoformat() if membership.end_date else None,
                'freeze_count': membership.freeze_count,
            }
            try:
                result = apply_freeze(
                    membership,
                    reason=form.cleaned_data['reason'],
                    start_date=form.cleaned_data['suspension_start_date'],
                    end_date=form.cleaned_data['suspension_end_date'],
                    user=request.user,
                    fee_amount=form.cleaned_data.get('fee_amount'),
                    generate_invoice=bool(form.cleaned_data.get('generate_invoice')),
                    also_block_device=bool(form.cleaned_data.get('also_block_device')),
                    payment_method=form.cleaned_data.get('payment_method') or 'CASH',
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return render(request, 'members/membership_freeze_form.html', {
                    'member': member,
                    'membership': membership,
                    'form': form,
                    'membership_settings': settings,
                })
            membership.refresh_from_db()
            log_audit(
                model_name='MemberMembership',
                object_id=membership.pk,
                action='SUSPEND',
                user=request.user,
                before_data=before,
                after_data={
                    'is_suspended': membership.is_suspended,
                    'freeze_pending': membership.freeze_pending,
                    'suspension_start_date': form.cleaned_data['suspension_start_date'].isoformat(),
                    'suspension_end_date': form.cleaned_data['suspension_end_date'].isoformat(),
                    'reason': form.cleaned_data['reason'],
                    'freeze_count': membership.freeze_count,
                    'fee': str(result['event'].fee_amount),
                    'also_blocked_device': result['blocked_device'],
                },
                request=request,
            )
            from members.utils.client_messages import format_display_date
            freeze_start = format_display_date(form.cleaned_data['suspension_start_date'])
            freeze_end = format_display_date(form.cleaned_data['suspension_end_date'])
            when = f'scheduled {freeze_start}' if result['scheduled'] else 'started'
            log_activity(
                user=request.user,
                action='Membership Freeze Scheduled' if result['scheduled'] else 'Membership Frozen',
                description=(
                    f'Freeze {when} for {member.name} (Reg {member.reg_no}) '
                    f'until {freeze_end}'
                ),
                request=request,
            )
            if result['scheduled']:
                messages.success(
                    request,
                    'Freeze scheduled. Entry pauses on the start date; end date extends on unfreeze.',
                )
            else:
                messages.success(
                    request,
                    'Membership frozen. No gym entry while frozen; end date extends on unfreeze.',
                )
            if result['payment'] and result['payment'].generate_invoice:
                return redirect(
                    'members:generate_invoice',
                    pk=member.pk,
                    payment_pk=result['payment'].pk,
                )
            return redirect('members:member_detail', pk=pk)
    else:
        from members.models import GymProfileSettings
        gym_settings = GymProfileSettings.load()
        form = FreezeMembershipForm(
            membership=membership,
            settings=settings,
            initial={'also_block_device': gym_settings.auto_block_on_freeze},
        )

    return render(request, 'members/membership_freeze_form.html', {
        'member': member,
        'membership': membership,
        'form': form,
        'membership_settings': settings,
    })


@login_required
def unfreeze_membership(request, pk, membership_pk):
    """Unfreeze a membership and extend end_date by days frozen."""
    from members.utils.membership_freeze import end_freeze, preview_unfreeze_extension

    if not has_model_permission(request.user, 'MemberMembership', 'freeze'):
        raise PermissionDenied('You do not have permission to unfreeze memberships.')

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)

    if not membership.is_suspended and not membership.freeze_pending:
        messages.info(request, 'This membership is not frozen.')
        return redirect('members:member_detail', pk=pk)

    preview = preview_unfreeze_extension(membership)

    if request.method == 'POST':
        before = {
            'is_suspended': membership.is_suspended,
            'freeze_pending': membership.freeze_pending,
            'suspension_start_date': (
                membership.suspension_start_date.isoformat()
                if membership.suspension_start_date else None
            ),
            'end_date': membership.end_date.isoformat() if membership.end_date else None,
        }
        result = end_freeze(membership, user=request.user)
        log_audit(
            model_name='MemberMembership',
            object_id=membership.pk,
            action='UNSUSPEND',
            user=request.user,
            before_data=before,
            after_data={
                'is_suspended': False,
                'end_date': (
                    result['new_end'].isoformat() if result['new_end'] else None
                ),
                'days_applied': result['frozen_days'],
            },
            request=request,
        )
        log_activity(
            user=request.user,
            action='Membership Unfrozen',
            description=(
                f'Unfroze membership for {member.name} (Reg {member.reg_no}); '
                f'+{result["frozen_days"]} day(s), end {result["old_end"]} → {result["new_end"]}'
            ),
            request=request,
        )
        if result['cancelled_scheduled']:
            messages.success(request, 'Scheduled freeze cancelled. End date unchanged.')
        else:
            from members.utils.client_messages import format_display_date
            messages.success(
                request,
                f'Membership unfrozen. Applied +{result["frozen_days"]} day(s); '
                f'end date is now {format_display_date(result["new_end"])}. '
                f'Unused planned days were not added.',
            )
        return redirect('members:member_detail', pk=pk)

    return render(request, 'members/membership_unfreeze_confirm.html', {
        'member': member,
        'membership': membership,
        'preview': preview,
    })


@login_required
def membership_settings(request):
    """Gym-wide freeze policy (GymOWl Configuration → Allow Freeze / min-max days)."""
    from decimal import Decimal, InvalidOperation

    from members.models import MembershipSettings

    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)

    settings_obj = MembershipSettings.load()
    if request.method == 'POST':
        settings_obj.allow_freeze_membership = request.POST.get(
            'allow_freeze_membership'
        ) in ('1', 'on', 'true', 'yes')
        settings_obj.require_freeze_fee = request.POST.get(
            'require_freeze_fee'
        ) in ('1', 'on', 'true', 'yes')
        try:
            settings_obj.minimum_freeze_days = max(
                1, int(request.POST.get('minimum_freeze_days') or 1)
            )
        except (TypeError, ValueError):
            settings_obj.minimum_freeze_days = 1
        try:
            settings_obj.maximum_freeze_days = max(
                0, int(request.POST.get('maximum_freeze_days') or 0)
            )
        except (TypeError, ValueError):
            settings_obj.maximum_freeze_days = 90
        freq_raw = (request.POST.get('freeze_frequency') or '').strip()
        if freq_raw == '':
            settings_obj.freeze_frequency = None
        else:
            try:
                settings_obj.freeze_frequency = max(1, int(freq_raw))
            except (TypeError, ValueError):
                messages.error(request, 'Freeze frequency must be a positive number or blank.')
                return render(request, 'members/membership_settings.html', {
                    'settings': settings_obj,
                })
        try:
            settings_obj.default_freeze_fee = max(
                Decimal('0'),
                Decimal(str(request.POST.get('default_freeze_fee') or '0')),
            )
        except (InvalidOperation, TypeError, ValueError):
            settings_obj.default_freeze_fee = Decimal('0')
        settings_obj.save()
        # Keep GymProfileSettings mirror in sync (Configuration checkbox + brand flags).
        from members.models import GymProfileSettings
        profile = GymProfileSettings.load()
        if profile.allow_freeze_membership != settings_obj.allow_freeze_membership:
            profile.allow_freeze_membership = settings_obj.allow_freeze_membership
            profile.save(update_fields=['allow_freeze_membership', 'updated_at'])
        messages.success(request, 'Membership freeze settings saved.')
        return redirect('members:membership_settings')

    return render(request, 'members/membership_settings.html', {
        'settings': settings_obj,
    })


@login_required
def tax_invoice_settings(request):
    """Invoice settings: GSTIN, bill prefix, terms, and template size."""
    import re

    from members.models import GymTaxSettings
    from members.utils.invoice_series import (
        indian_fy_label,
        normalize_invoice_prefix,
        peek_next_invoice_number,
    )

    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)

    settings_obj = GymTaxSettings.load()

    def _form_ctx(**overrides):
        prefix = normalize_invoice_prefix(
            overrides.get('form_invoice_prefix', settings_obj.invoice_prefix)
        )
        preview = peek_next_invoice_number(prefix=prefix)
        seq = preview.rsplit('/', 1)[-1] if '/' in preview else '1'
        ctx = {
            'settings': settings_obj,
            'form_gstin': settings_obj.gstin,
            'form_invoice_prefix': prefix,
            'form_template_size': settings_obj.template_size,
            'form_terms_all': settings_obj.terms_all,
            'template_size_choices': GymTaxSettings.TEMPLATE_SIZE_CHOICES,
            'invoice_fy_label': indian_fy_label(),
            'invoice_next_preview': preview,
            'invoice_next_seq': seq,
        }
        ctx.update(overrides)
        if 'form_invoice_prefix' in overrides:
            ctx['form_invoice_prefix'] = normalize_invoice_prefix(overrides['form_invoice_prefix'])
            ctx['invoice_next_preview'] = peek_next_invoice_number(
                prefix=ctx['form_invoice_prefix']
            )
            ctx['invoice_next_seq'] = ctx['invoice_next_preview'].rsplit('/', 1)[-1]
        return ctx

    if request.method == 'POST':
        gstin = (request.POST.get('gstin') or '').strip().upper()
        invoice_prefix = normalize_invoice_prefix(request.POST.get('invoice_prefix'))
        template_size = (request.POST.get('template_size') or GymTaxSettings.TEMPLATE_A4).strip().upper()
        if template_size not in {c[0] for c in GymTaxSettings.TEMPLATE_SIZE_CHOICES}:
            template_size = GymTaxSettings.TEMPLATE_A4
        terms_all = (request.POST.get('terms_all') or '').strip()
        if gstin and not re.fullmatch(
            r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$',
            gstin,
        ):
            messages.error(
                request,
                'GSTIN must be 15 characters in the standard Indian format, or left blank.',
            )
            return render(
                request,
                'members/tax_invoice_settings.html',
                _form_ctx(
                    form_gstin=gstin,
                    form_invoice_prefix=invoice_prefix,
                    form_template_size=template_size,
                    form_terms_all=terms_all,
                ),
            )
        before = {
            'gstin': settings_obj.gstin,
            'invoice_prefix': settings_obj.invoice_prefix,
            'template_size': settings_obj.template_size,
            'terms_all': settings_obj.terms_all,
        }
        settings_obj.gstin = gstin
        settings_obj.invoice_prefix = invoice_prefix
        settings_obj.template_size = template_size
        settings_obj.terms_all = terms_all
        settings_obj.save()
        log_activity(
            request.user,
            'Invoice Settings Updated',
            (
                f'GSTIN={"(blank)" if not gstin else gstin}; '
                f'Prefix={settings_obj.invoice_prefix}; '
                f'Template={settings_obj.template_size}; '
                f'Terms={len(terms_all)} chars'
            ),
            request=request,
            additional_data={
                'before': before,
                'after': {
                    'gstin': gstin,
                    'invoice_prefix': settings_obj.invoice_prefix,
                    'template_size': settings_obj.template_size,
                    'terms_all': terms_all,
                },
            },
        )
        messages.success(
            request,
            'Invoice settings saved. New invoices use the updated prefix; '
            'existing bill numbers are unchanged.',
        )
        return redirect('members:tax_invoice_settings')

    return render(request, 'members/tax_invoice_settings.html', _form_ctx())


@login_required
def gym_details_settings(request):
    """Facility profile (GymOWl Setting → Gym Details). GST owned by Tax & Invoice."""
    from gym_manager.brand import gym_accent_color
    from members.models import GymProfileSettings, GymTaxSettings
    from members.utils.mail import client_from_email
    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)

    profile = GymProfileSettings.load()
    tax = GymTaxSettings.load()

    def _ctx(**overrides):
        from members.utils.gym_logo import gym_logo_display_url

        return {
            'profile': profile,
            'form_name': overrides.get('form_name', profile.name),
            'form_short_name': overrides.get('form_short_name', profile.short_name),
            'form_branch': overrides.get('form_branch', profile.branch),
            'form_address': overrides.get('form_address', profile.address),
            'form_contact': overrides.get('form_contact', profile.contact),
            'form_tagline': overrides.get('form_tagline', profile.tagline),
            'form_accent_color': overrides.get(
                'form_accent_color',
                (profile.accent_color or '').strip() or gym_accent_color(),
            ),
            'tax_gstin': (tax.gstin or '').strip(),
            'logo_preview_url': gym_logo_display_url(profile),
            'client_from_email': client_from_email() or '',
        }

    if request.method == 'POST':
        from members.utils.gym_logo import clear_gym_logo, save_gym_logo

        name = (request.POST.get('name') or '').strip()
        short_name = (request.POST.get('short_name') or '').strip()
        branch = (request.POST.get('branch') or '').strip()
        address = (request.POST.get('address') or '').strip()
        contact = (request.POST.get('contact') or '').strip()
        tagline = (request.POST.get('tagline') or '').strip()
        # Do not force a brand hex into DB when the field is blank — brand.py / env fallback.
        accent_color = (request.POST.get('accent_color') or '').strip()
        if not name:
            messages.error(request, 'Gym name is required.')
            return render(
                request,
                'members/gym_details_settings.html',
                _ctx(
                    form_name=name,
                    form_short_name=short_name,
                    form_branch=branch,
                    form_address=address,
                    form_contact=contact,
                    form_tagline=tagline,
                    form_accent_color=accent_color or gym_accent_color(),
                ),
            )
        profile.name = name
        profile.short_name = short_name
        profile.branch = branch
        profile.address = address
        profile.contact = contact
        profile.tagline = tagline
        profile.accent_color = accent_color

        # Notification toggles (checkboxes)
        profile.notify_new_member = bool(request.POST.get('notify_new_member'))
        profile.notify_membership_expiry = bool(request.POST.get('notify_membership_expiry'))
        profile.notify_payment_received = bool(request.POST.get('notify_payment_received'))
        # Feature flags live only on Configuration — never rewrite them from Gym Details
        # (this form has no flag checkboxes; treating absent POST as False wiped gym settings).
        profile.save()

        if request.POST.get('clear_logo') in ('1', 'on', 'true', 'yes'):
            clear_gym_logo(profile)
        uploaded = request.FILES.get('logo')
        if uploaded:
            ok, err = save_gym_logo(profile, uploaded)
            if not ok:
                messages.error(request, err or 'Logo could not be saved.')
                return render(request, 'members/gym_details_settings.html', _ctx())
        messages.success(
            request,
            'Gym details saved. Invoices and app chrome use these values immediately.',
        )
        return redirect('members:gym_details_settings')

    return render(request, 'members/gym_details_settings.html', _ctx())


@login_required
@require_http_methods(['GET', 'POST'])
def gym_configuration_settings(request):
    """Gym-wide allow/deny switches (GymOWL Configuration parity). Deep settings live elsewhere."""
    from members.models import GymProfileSettings, MembershipSettings

    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)

    profile = GymProfileSettings.load()
    membership_settings = MembershipSettings.load()

    if request.method == 'POST':
        def _flag(name):
            return bool(request.POST.get(name))

        # Terms → Tax & Invoice. Automation → Door access. Happy hours stub untouched.
        try:
            profile.attendance_followup_days = max(1, int(request.POST.get('attendance_followup_days') or 7))
        except (ValueError, TypeError):
            profile.attendance_followup_days = 7
        profile.allow_back_date_invoice = _flag('allow_back_date_invoice')
        profile.allow_edit_member_profile = _flag('allow_edit_member_profile')
        profile.allow_delete_membership = _flag('allow_delete_membership')
        profile.allow_transfer_membership = _flag('allow_transfer_membership')
        profile.allow_upgrade_membership = _flag('allow_upgrade_membership')
        membership_settings.allow_freeze_membership = _flag('allow_freeze_membership')
        membership_settings.save(update_fields=['allow_freeze_membership', 'updated_at'])
        profile.allow_freeze_membership = membership_settings.allow_freeze_membership
        profile.apply_gst = False
        profile.allow_change_package_start_date = _flag('allow_change_package_start_date')
        profile.allow_addon_days = _flag('allow_addon_days')
        profile.allow_delete_enquiry = _flag('allow_delete_enquiry')
        profile.allow_member_search_in_attendance = _flag('allow_member_search_in_attendance')
        profile.allow_push_fingerprint = _flag('allow_push_fingerprint')
        profile.allow_referral = _flag('allow_referral')
        profile.allow_sms = _flag('allow_sms')
        profile.allow_email = _flag('allow_email')
        # Owner alerts are email-only; do not toggle allow_owner_sms from this form.
        profile.allow_owner_email = _flag('allow_owner_email')
        profile.allow_owner_login_email = _flag('allow_owner_login_email')
        profile.save()
        messages.success(request, 'Configuration saved.')
        return redirect('members:gym_configuration_settings')

    return render(request, 'members/gym_configuration_settings.html', {
        'profile': profile,
        'membership_settings': membership_settings,
    })


def _biometric_redirect(request, pk):
    """Return to a same-host `next` (e.g. member profile Biometric section) or the biometric page."""
    from django.utils.http import url_has_allowed_host_and_scheme
    nxt = (request.POST.get('next') or '').strip()
    if nxt and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(nxt)
    return redirect('members:member_biometric', pk=pk)


@login_required
def member_biometric(request, pk):
    """Member biometric / Essl surface (GymOWl Biometric tab parity)."""
    from members.models import Device, DeviceBioTemplate, DeviceCommandLog, DeviceCommandQueue, DevicePinUser, DeviceUserMapping
    from members.utils.device_access import device_commands_live, queue_device_command

    if not has_model_permission(request.user, 'Member', 'view'):
        raise PermissionDenied('You do not have permission to view members.')

    member = get_object_or_404(Member.objects, pk=pk)
    can_change = has_model_permission(request.user, 'Member', 'change') or request.user.is_superuser

    _action_labels = {
        'BLOCK': ('Device Block', 'suspended', 'Member suspended from readers (saved face kept).'),
        'UNBLOCK': ('Device Unblock', 'restored', 'Member restored on readers (name + saved face when available).'),
        'ENROLL': ('Device Enroll', 'enrolled', 'Member pushed to reader.'),
        'DELETE': ('Device Remove', 'removed from device', 'Member removed from reader.'),
    }

    if request.method == 'POST':
        if not can_change:
            raise PermissionDenied('You do not have permission to change device access.')
        action = (request.POST.get('action') or '').strip().upper()
        if action == 'FLUSH_QUEUE':
            qs = DeviceCommandQueue.objects.filter(
                linked_log__member=member,
                status__in=[DeviceCommandQueue.STATUS_PENDING, DeviceCommandQueue.STATUS_SENT],
            )
            log_ids = list(qs.values_list('linked_log_id', flat=True).distinct())
            flushed = qs.update(status=DeviceCommandQueue.STATUS_FAILED)
            # Also update the linked DeviceCommandLog so the activity table shows "Failed"
            if log_ids:
                DeviceCommandLog.objects.filter(
                    pk__in=[lid for lid in log_ids if lid],
                    status=DeviceCommandLog.STATUS_QUEUED,
                ).update(status=DeviceCommandLog.STATUS_FAILED)
            messages.success(request, f'Flushed {flushed} in-flight command(s) for this member.')
            return _biometric_redirect(request, pk)

        action_map = {
            'BLOCK': DeviceCommandLog.ACTION_BLOCK,
            'UNBLOCK': DeviceCommandLog.ACTION_UNBLOCK,
            'ENROLL': DeviceCommandLog.ACTION_ENROLL,
            'DELETE': DeviceCommandLog.ACTION_DELETE,
        }
        if action not in action_map:
            messages.error(request, 'Unknown biometric action.')
        else:
            try:
                log = queue_device_command(
                    member,
                    action=action_map[action],
                    requested_by=request.user,
                )
                label, verb, msg = _action_labels[action]
                log_activity(
                    user=request.user,
                    action=label,
                    description=f'{member.name} {verb} ({log.status})',
                    request=request,
                )
                messages.success(request, msg)
            except ValueError as exc:
                messages.error(request, str(exc))
        return _biometric_redirect(request, pk)

    mappings = list(
        DeviceUserMapping.objects.filter(member=member)
        .select_related('device')
        .order_by('-updated_at')[:20]
    )
    commands = (
        DeviceCommandLog.objects.filter(member=member)
        .select_related('requested_by')
        .order_by('-created_at')[:20]
    )
    active_mapping = next((m for m in mappings if m.is_active), None)
    device_count = Device.objects.filter(is_active=True).count()
    device_pin = member.terminal_pin

    # Device-side enrollment status from last USERINFO sync
    device_users = []
    if device_pin:
        device_users = list(
            DevicePinUser.objects.filter(pin=device_pin)
            .select_related('device')
            .order_by('device__device_type')
        )

    # Any commands currently in-flight for this member
    pending_commands = []
    if device_pin:
        pending_commands = list(
            DeviceCommandQueue.objects.filter(
                linked_log__member=member,
                status__in=[DeviceCommandQueue.STATUS_PENDING, DeviceCommandQueue.STATUS_SENT],
            ).select_related('device').order_by('-created_at')[:10]
        )

    has_saved_face = bool(
        device_pin and DeviceBioTemplate.objects.filter(pin=device_pin).exists()
    )

    return render(request, 'members/member_biometric.html', {
        'member': member,
        'mappings': mappings,
        'commands': commands,
        'can_change_device': can_change,
        'device_commands_live': device_commands_live(),
        'device_pin': device_pin,
        'is_enrolled': bool(active_mapping),
        'active_mapping': active_mapping,
        'device_count': device_count,
        'device_users': device_users,
        'pending_commands': pending_commands,
        'has_saved_face': has_saved_face,
    })


@login_required
def delete_membership(request, pk, membership_pk):
    """Delete a specific membership and all related information."""
    if not has_model_permission(request.user, 'MemberMembership', 'delete'):
        raise PermissionDenied("You do not have permission to delete memberships.")
    from members.utils.gym_config import gym_config_allows
    if not gym_config_allows(request.user, 'allow_delete_membership'):
        raise PermissionDenied("Membership deletion is disabled by your gym configuration.")
    
    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)
    
    if request.method == 'POST':
        # Get all related payment records linked to this membership
        from members.utils.combined_programme import (
            membership_has_other_programme_lines,
            payments_linked_to_membership,
            remaining_period_on_payment,
        )
        related_payments = list(payments_linked_to_membership(membership))
        payment_count = len(related_payments)
        
        # Capture data before deletion for audit
        before_data = {
            'plan': membership.plan,
            'start_date': membership.start_date.isoformat() if membership.start_date else None,
            'end_date': membership.end_date.isoformat() if membership.end_date else None,
            'membership_type': membership.membership_type,
            'program_type': membership.program_type,
            'notes': membership.notes,
            'related_payments_count': payment_count,
        }
        
        # Delete payments that belong only to this membership.
        # Combined bills keep the shared payment and the other programme line.
        deleted_payments = 0
        if payment_count > 0:
            from members.models import PaymentInvoiceLine
            for payment in related_payments:
                if membership_has_other_programme_lines(payment, membership):
                    PaymentInvoiceLine.objects.filter(
                        payment=payment, period=membership,
                    ).delete()
                    if payment.period_id == membership.pk:
                        remaining = remaining_period_on_payment(payment, membership)
                        payment.period = remaining
                        payment.save(update_fields=['period'])
                    continue
                payment.delete()
                deleted_payments += 1
            payment_count = deleted_payments
        
        # Log the deletion before actually deleting the membership
        log_audit(
            model_name='MemberMembership',
            object_id=membership.pk,
            action='DELETE',
            before_data=before_data,
            after_data=None,
            user=request.user,
            request=request,
            reason=f'Membership deleted for {member.name} (including {payment_count} related payment(s))'
        )
        
        # Log activity
        membership_details = f"{membership.membership_type} ({membership.plan}) from {membership.start_date.strftime('%d-%m-%Y')} to {membership.end_date.strftime('%d-%m-%Y')}"
        payment_info = f" and {payment_count} related payment record(s)" if payment_count > 0 else ""
        log_activity(
            user=request.user,
            action='Membership Deleted',
            description=f'Deleted {membership_details} for {member.name}{payment_info}',
            request=request
        )
        
        # Delete the membership itself
        membership.delete()

        # If nothing active remains, remove door access (same contract as expiry).
        try:
            from django.utils import timezone as dj_tz
            from members.models import DeviceCommandLog, GymProfileSettings
            from members.utils.device_access import queue_device_command
            from members.utils.scheduled_blocks import cancel_scheduled_blocks, schedule_block_for_membership

            _gym = GymProfileSettings.load()
            today = dj_tz.localdate()
            still_active = MemberMembership.objects.filter(
                member=member,
                start_date__lte=today,
                end_date__gte=today,
                transferred_to__isnull=True,
                is_suspended=False,
            ).exists()
            member.refresh_from_db(fields=['is_device_blocked'])
            if still_active:
                latest = (
                    MemberMembership.objects.filter(member=member)
                    .order_by('-end_date', '-pk')
                    .first()
                )
                if latest:
                    schedule_block_for_membership(latest)
            else:
                cancel_scheduled_blocks(member, reason='membership deleted — no active period')
                if (
                    _gym.allow_push_fingerprint
                    and _gym.auto_block_on_expiry
                    and not member.is_device_blocked
                    and member.terminal_pin
                ):
                    queue_device_command(
                        member,
                        action=DeviceCommandLog.ACTION_BLOCK,
                        requested_by=request.user,
                        detail='auto: membership deleted — no active period left',
                    )
        except Exception:
            logging.getLogger(__name__).exception(
                'delete-membership device sync failed member=%s', member.pk
            )
        
        if payment_count > 0:
            messages.success(request, f"Membership and {payment_count} related payment(s) deleted successfully for {member.name}.")
        else:
            messages.success(request, f"Membership deleted successfully for {member.name}.")
        
        return redirect('members:member_detail', pk=pk)
    
    # For GET request, show confirmation page with related information
    from members.utils.combined_programme import payments_linked_to_membership
    related_payments = payments_linked_to_membership(membership)
    return render(request, 'members/membership_confirm_delete.html', {
        'member': member,
        'membership': membership,
        'related_payments': related_payments,
        'payment_count': related_payments.count(),
    })

# ===== AUDIT DASHBOARD AND MANAGEMENT VIEWS =====

@login_required
def audit_dashboard(request):
    """Audit dashboard showing system activity and logs."""
    if not has_model_permission(request.user, 'AuditLog', 'view'):
        raise PermissionDenied("You do not have permission to view audit logs.")
    
    # Get recent audit logs
    recent_audits = AuditLog.objects.select_related('changed_by').order_by('-changed_at')[:50]
    
    # Get recent activities
    recent_activities = ActivityLog.objects.select_related('user').order_by('-timestamp')[:30]
    
    # Get audit statistics
    from django.db.models import Count
    from django.utils import timezone
    from datetime import timedelta
    
    today = timezone.now().date()
    week_ago = today - timedelta(days=7)
    
    audit_stats = {
        'total_audits': AuditLog.objects.count(),
        'today_audits': AuditLog.objects.filter(changed_at__date=today).count(),
        'week_audits': AuditLog.objects.filter(changed_at__date__gte=week_ago).count(),
        'top_actions': AuditLog.objects.values('action').annotate(count=Count('action')).order_by('-count')[:5],
        'top_users': AuditLog.objects.filter(changed_by__isnull=False).values('changed_by__username').annotate(count=Count('changed_by')).order_by('-count')[:5],
    }
    
    return render(request, 'members/audit_dashboard.html', {
        'recent_audits': recent_audits,
        'recent_activities': recent_activities,
        'audit_stats': audit_stats,
    })

@login_required
def audit_log_view(request):
    """Detailed audit log view with filtering."""
    if not has_model_permission(request.user, 'AuditLog', 'view'):
        raise PermissionDenied("You do not have permission to view audit logs.")
    
    from django.core.paginator import Paginator
    from django.db.models import Q
    
    # Get filter parameters
    action_filter = request.GET.get('action', '')
    model_filter = request.GET.get('model', '')
    user_filter = request.GET.get('user', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    
    # Build query
    queryset = AuditLog.objects.select_related('changed_by').order_by('-changed_at')
    
    if action_filter:
        queryset = queryset.filter(action=action_filter)
    if model_filter:
        queryset = queryset.filter(model_name__icontains=model_filter)
    if user_filter:
        queryset = queryset.filter(changed_by__username__icontains=user_filter)
    if date_from:
        queryset = queryset.filter(changed_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(changed_at__date__lte=date_to)
    
    # Paginate results
    paginator = Paginator(queryset, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # Get filter options
    actions = AuditLog.ACTION_CHOICES
    models = AuditLog.objects.values_list('model_name', flat=True).distinct().order_by('model_name')
    users = AuditLog.objects.filter(changed_by__isnull=False).values_list('changed_by__username', flat=True).distinct().order_by('changed_by__username')
    
    return render(request, 'members/audit_log.html', {
        'page_obj': page_obj,
        'actions': actions,
        'models': models,
        'users': users,
        'filters': {
            'action': action_filter,
            'model': model_filter,
            'user': user_filter,
            'date_from': date_from,
            'date_to': date_to,
        }
    })

@login_required
def activity_log_view(request):
    """User activity log view."""
    if not (
        has_model_permission(request.user, 'ActivityLog', 'view')
        or has_model_permission(request.user, 'AuditLog', 'view')
    ):
        raise PermissionDenied("You do not have permission to view activity logs.")
    
    from django.core.paginator import Paginator
    
    # Get filter parameters
    user_filter = request.GET.get('user', '')
    action_filter = request.GET.get('action', '')
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    
    # Build query
    queryset = ActivityLog.objects.select_related('user').order_by('-timestamp')
    
    if user_filter:
        queryset = queryset.filter(user__username__icontains=user_filter)
    if action_filter:
        queryset = queryset.filter(action__icontains=action_filter)
    if date_from:
        queryset = queryset.filter(timestamp__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(timestamp__date__lte=date_to)
    
    # Paginate results
    paginator = Paginator(queryset, 50)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    
    # Get filter options
    users = ActivityLog.objects.values_list('user__username', flat=True).distinct().order_by('user__username')
    actions = ActivityLog.objects.values_list('action', flat=True).distinct().order_by('action')
    
    return render(request, 'members/activity_log.html', {
        'page_obj': page_obj,
        'users': users,
        'actions': actions,
        'filters': {
            'user': user_filter,
            'action': action_filter,
            'date_from': date_from,
            'date_to': date_to,
        }
    })


def _membership_duration_label(membership):
    """Human duration for ID card / invoice-style display."""
    if not membership:
        return '—'
    if membership.start_date and membership.end_date:
        start = membership.start_date
        end = membership.end_date
        days = (end - start).days
        if days <= 1:
            return '1 Day'
        if 15 <= days <= 20:
            return f'{days} Days'
        year_diff = end.year - start.year
        month_diff = end.month - start.month
        day_diff = end.day - start.day
        total_months = year_diff * 12 + month_diff
        if day_diff < 0:
            total_months -= 1
        if total_months <= 0 and days >= 28:
            total_months = 1
        if total_months <= 0:
            return f'{days} Days'
        if total_months == 1:
            return '1 Month'
        return f'{total_months} Months'
    if membership.package_id:
        try:
            pkg = membership.package
            unit = (pkg.duration_unit or 'months').lower().rstrip('s')
            value = pkg.duration_value or 1
            label = unit if value == 1 else f'{unit}s'
            return f'{value} {label.title()}'
        except Exception:
            pass
    return '—'


def _build_id_card_context(member, membership):
    """Template context for membership ID card preview / print."""
    from decimal import Decimal
    from gym_manager.brand import brand_context
    from members.models import GymTaxSettings
    from members.utils.invoice_pdf import logo_data_uri, signature_data_uri

    gym = brand_context()
    tax = GymTaxSettings.load()
    pos = (tax.place_of_supply or 'Gujarat').strip() or 'Gujarat'
    from members.templatetags.payment_tags import latest_sale_payment_for_period

    # Latest sale/upgrade receipt — not the original 1-month bill after upgrade.
    payment = latest_sale_payment_for_period(membership)

    enrolled_for = '—'
    if membership.package_id and membership.package:
        enrolled_for = membership.package.name
    elif membership.plan:
        enrolled_for = membership.get_plan_display()
    elif membership.membership_type:
        enrolled_for = membership.membership_type

    batch_label = '—'
    if membership.program_type == 'PP' or membership.membership_type == 'Personal Programme':
        batch_label = 'Personal Programme'
    elif membership.program_type == 'GP' or membership.membership_type == 'Gym':
        batch_label = 'General Programme'

    fees = '—'
    receipt_no = '—'
    payment_type = '—'
    transaction = '—'
    if payment:
        amount = payment.amount if payment.amount is not None else Decimal('0')
        fees = f'₹{amount:,.0f}'
        receipt_no = (payment.invoice_number or '').strip() or f'{payment.pk:03d}'
        payment_type = (
            payment.get_payment_method_display()
            if payment.payment_method
            else payment.get_payment_type_display()
        ) or '—'
        transaction = (
            (payment.transaction_id or '').strip()
            or (payment.upi_or_ref or '').strip()
            or '—'
        )

    return {
        'member': member,
        'membership': membership,
        'gym': gym,
        'logo_data_uri': logo_data_uri(gym.get('logo') or ''),
        'signature_data_uri': signature_data_uri(gym.get('signature') or ''),
        'membership_no': (member.reg_no or '').strip() or '—',
        'member_name': (member.name or '').strip() or '—',
        'contact_no': (member.phone or '').strip() or '—',
        'blood_group': (getattr(member, 'blood_group', None) or '').strip() or '—',
        'enrolled_for': enrolled_for,
        'batch_label': batch_label,
        'valid_till': (
            membership.end_date.strftime('%d-%m-%Y') if membership.end_date else '—'
        ),
        'receipt_no': receipt_no,
        'duration_label': _membership_duration_label(membership),
        'fees': fees,
        'payment_type': payment_type,
        'transaction': transaction,
        'jurisdiction': f'Subject to {pos} Jurisdiction',
        'photo_url': member.photo_url if getattr(member, 'has_photo', False) else '',
    }


@login_required
def member_id_card(request, pk, membership_pk):
    """ID card preview (front + reverse) for a membership period."""
    if not has_model_permission(request.user, 'Member', 'view'):
        raise PermissionDenied('You do not have permission to view ID cards.')

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)
    ctx = _build_id_card_context(member, membership)
    ctx['auto_print'] = False
    log_activity(
        user=request.user,
        action='ID Card Preview',
        description=f'Opened ID card for {member.name} (membership #{membership.pk})',
        request=request,
    )
    return render(request, 'members/member_id_card.html', ctx)


@login_required
def member_id_card_print(request, pk, membership_pk):
    """Printable ID card surface; triggers browser print dialog."""
    if not has_model_permission(request.user, 'Member', 'view'):
        raise PermissionDenied('You do not have permission to print ID cards.')

    member = get_object_or_404(Member.objects, pk=pk)
    membership = get_object_or_404(MemberMembership.objects, pk=membership_pk, member=member)
    ctx = _build_id_card_context(member, membership)
    ctx['auto_print'] = True
    log_activity(
        user=request.user,
        action='ID Card Print',
        description=f'Printed ID card for {member.name} (membership #{membership.pk})',
        request=request,
    )
    return render(request, 'members/member_id_card.html', ctx)


INVOICE_BALANCE_MODES = ('issued', 'current')


def _invoice_balance_mode(request):
    """Invoice screen toggle: ?balance=issued|current (also posted by send forms)."""
    mode = request.POST.get('balance') or request.GET.get('balance') or 'issued'
    return mode if mode in INVOICE_BALANCE_MODES else 'issued'


def _invoice_show_comment(request):
    """Invoice screen checkbox: ?comment=0 (or posted comment=0) leaves the Comment off."""
    value = request.POST.get('comment') or request.GET.get('comment') or '1'
    return value != '0'


def _apply_invoice_comment_choice(invoice_data, request):
    """Email / WhatsApp PDF honour the screen's "Print comment" checkbox."""
    if not _invoice_show_comment(request):
        invoice_data['comments'] = ''
    return invoice_data


def _build_invoice_context(payment, balance_mode='issued'):
    """Shared invoice template context for view + email.

    balance_mode: 'issued' prints the balance as on the bill date (a reprint never
    changes); 'current' counts dues collected later as paid on this bill.
    """
    if balance_mode not in INVOICE_BALANCE_MODES:
        balance_mode = 'issued'
    from django.db.models import Sum
    from decimal import Decimal
    from members.utils.combined_programme import (
        is_superseded_payment,
        strip_combined_internal_notes,
        superseded_log_rows,
    )

    member = payment.member
    is_refund = payment.refers_to is not None
    original_payment = payment.refers_to if is_refund else payment

    refund_info = None
    if is_refund:
        all_refunds = PaymentHistory.objects.filter(
            refers_to=original_payment
        ).order_by('payment_date', 'pk')
        total_refunded = all_refunds.aggregate(total=Sum('amount'))['total'] or 0
        original_amount = original_payment.amount
        net_amount = original_amount - total_refunded
        refund_details = []
        for idx, refund in enumerate(all_refunds, 1):
            refund_details.append({
                'number': idx,
                'date': refund.payment_date.strftime('%d-%m-%Y') if refund.payment_date else 'N/A',
                'amount': refund.amount,
                'notes': refund.notes or 'No notes',
                'is_current': refund.pk == payment.pk,
            })
        refund_info = {
            'original_amount': original_amount,
            'total_refunded': total_refunded,
            'net_amount': net_amount,
            'refund_details': refund_details,
            'current_refund_amount': payment.amount,
        }
        period = original_payment.period if original_payment.period else payment.period
        payment_method = original_payment.payment_method or payment.payment_method or 'CASH'
        display_amount = refund_info['net_amount'] or Decimal('0')
        bill_no = (payment.invoice_number or '').strip() or f"REF-{payment.pk:03d}"
    else:
        period = payment.period
        payment_method = payment.payment_method or 'CASH'
        display_amount = payment.amount or Decimal('0')
        bill_no = (payment.invoice_number or '').strip() or f"{payment.pk:03d}"

    inv_date = (
        getattr(payment, 'invoice_date', None)
        or payment.payment_date
        or timezone.localdate()
    )
    # GST removed from product — never show tax on any invoice (including reprints).
    show_taxes = False
    taxable = None
    tax_rate = Decimal('0')

    # Footer Discount: list − charged (no tax component).
    from decimal import ROUND_HALF_UP

    list_price = Decimal(str(display_amount or 0))
    # Prefer the package snapshotted on PaymentInvoiceLine — live period.package
    # may already be the upgrade target when reprinting the original sale bill.
    pkg = None
    try:
        line_pkg = (
            payment.invoice_lines.select_related('package')
            .order_by('line_no', 'pk')
            .first()
        )
        if line_pkg is not None and getattr(line_pkg, 'package_id', None):
            pkg = line_pkg.package
    except Exception:
        pkg = None
    if pkg is None:
        pkg = getattr(period, 'package', None) if period else None
    # Package list price only for plan sales — not transfer/freeze fees.
    plan_sale_types = {'GYM', 'PP', 'UPGRADE', 'RESALE'}
    if (
        pkg is not None
        and (payment.payment_type or '') in plan_sale_types
    ):
        # Prefer rack (list) then base as GymOWl "Membership Price".
        for candidate in (getattr(pkg, 'rack_rate', None), getattr(pkg, 'base_rate', None)):
            if candidate is None:
                continue
            try:
                cand = Decimal(str(candidate))
            except Exception:
                continue
            if cand > 0:
                list_price = cand
                break
    coupon_disc = payment.discount_amount
    if coupon_disc is not None:
        try:
            coupon_disc = Decimal(str(coupon_disc))
        except Exception:
            coupon_disc = Decimal('0')
    else:
        coupon_disc = Decimal('0')
    if coupon_disc > 0:
        list_price = max(list_price, Decimal(str(display_amount or 0)) + coupon_disc)

    commercial = max(Decimal('0'), list_price - Decimal(str(display_amount or 0)))
    gymowl_discount = commercial.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    payment_mode_label = (
        payment.get_payment_method_display()
        if payment.payment_method
        else payment_method
    )
    invoice_data = {
        'client_name': member.name,
        'client_phone': (member.phone or '').strip(),
        'client_email': (getattr(member, 'email', None) or '').strip(),
        'client_id': (getattr(member, 'client_id', None) or '').strip(),
        'client_gstin': (getattr(member, 'gstin', None) or '').strip(),
        'client_firm': (getattr(member, 'firm_name', None) or '').strip(),
        'payment_mode': payment_mode_label,
        'bill_no': bill_no,
        'start_date': period.start_date.strftime('%d-%m-%Y') if period else 'N/A',
        'end_date': period.end_date.strftime('%d-%m-%Y') if period else 'N/A',
        'particulars': f"Reg. No - {member.reg_no}",
        'rate': f"{display_amount:,.0f}",
        'amount': f"{display_amount:,.0f}",
        'invoice_amount': f"{display_amount:,.0f}",
        'invoice_date': inv_date.strftime('%d-%m-%Y') if hasattr(inv_date, 'strftime') else str(inv_date),
        'is_refund': is_refund,
        'refund_info': refund_info,
        'member': member,
        'payment': payment,
        'member_email': member.email,
        'show_taxes': False,
        'taxable_amount': '',
        'cgst_amount': '',
        'sgst_amount': '',
        'document_title': 'Invoice',
        'payment_type_label': payment.get_payment_type_display() if payment.payment_type else '',
        'plans_total': f"{list_price:,.2f}",
        'grand_total': f"{Decimal(str(display_amount or 0)):,.2f}",
        'discount_display': f"{gymowl_discount:,.2f}",
        'surcharge_display': (
            f"{Decimal(str(payment.surcharge_amount or 0)):,.2f}"
            if getattr(payment, 'surcharge_amount', None) is not None
            else '0.00'
        ),
        'show_discount_block': True,
    }

    from gym_manager.brand import brand_context
    from members.utils.invoice_pdf import logo_data_uri, signature_data_uri
    from members.utils.payment_staff import payment_staff_label_from_payment

    gym = brand_context()
    invoice_data['gym'] = gym
    invoice_data['logo_data_uri'] = logo_data_uri(gym.get('logo') or '')
    invoice_data['signature_data_uri'] = signature_data_uri(gym.get('signature') or '')

    def _invoice_received_by(row):
        label = payment_staff_label_from_payment(row)
        if label:
            return label
        short = (gym.get('short_name') or '').strip()
        if short:
            return short
        return 'Front desk'

    # Other receipts for the same sale: prefer explicit clears_payment links, else
    # same membership + payment type by date. Earlier → this is a balance receipt;
    # later → dues collected after this bill. Totals only — log prints this payment.
    earlier_sale_payments = []
    later_sale_payments = []
    if not is_refund:
        if getattr(payment, 'clears_payment_id', None):
            original = payment.clears_payment
            if original is not None:
                earlier_sale_payments = [original]
                later_sale_payments = list(
                    original.balance_receipts.exclude(pk=payment.pk).order_by(
                        'payment_date', 'pk'
                    )
                )
        elif period is not None:
            def _order_key(row):
                return (row.payment_date or date.min, row.pk)

            this_key = _order_key(payment)
            linked_later = list(
                payment.balance_receipts.order_by('payment_date', 'pk')
            )
            if linked_later:
                later_sale_payments = linked_later
            # Upgrade/resale/fee bills are standalone — never treat an earlier
            # upgrade on the same period as this bill's "original sale" (that made
            # ₹0-due upgrades with amount_paid typed in look like ₹3k balance dues).
            ptype = (payment.payment_type or '').upper()
            allow_sibling_balance_heuristic = ptype in ('GYM', 'PP')
            for row in PaymentHistory.objects.filter(
                member=member,
                period=period,
                payment_type=payment.payment_type,
                refers_to__isnull=True,
            ).exclude(pk=payment.pk):
                if is_superseded_payment(row):
                    continue
                if getattr(row, 'clears_payment_id', None) == payment.pk:
                    if row not in later_sale_payments:
                        later_sale_payments.append(row)
                    continue
                if getattr(row, 'clears_payment_id', None):
                    continue
                if not allow_sibling_balance_heuristic:
                    continue
                if _order_key(row) < this_key:
                    earlier_sale_payments.append(row)
                elif not linked_later:
                    later_sale_payments.append(row)
            earlier_sale_payments.sort(key=_order_key)
            later_sale_payments.sort(key=_order_key)

    def _log_money(value):
        return f'{Decimal(str(value or 0)):,.2f}'

    log_payments = [payment]

    from members.utils.payment_splits import split_tax_rows
    payment_log = []
    prior_rows = superseded_log_rows(payment)
    prior_paid = Decimal('0')
    for prior in prior_rows:
        try:
            prior_paid += Decimal(str(prior.get('amount_paid') or '0').replace(',', ''))
        except Exception:
            pass
    for row in log_payments:
        row_date = row.payment_date or inv_date
        row_bill = (row.invoice_number or '').strip() or f'{row.pk:03d}'
        base_meta = {
            'id': row.pk,
            'receipt_no': row_bill,
            'date': row_date.strftime('%d-%m-%Y') if hasattr(row_date, 'strftime') else str(row_date or ''),
            'received_by': _invoice_received_by(row),
        }
        split_rows = split_tax_rows(row)
        if prior_paid > 0 and len(split_rows) == 1:
            this_paid = max(Decimal('0'), Decimal(str(row.amount or 0)) - prior_paid)
            split_rows = [dict(split_rows[0])]
            money = f'{this_paid:,.2f}'
            split_rows[0]['amount'] = money
            split_rows[0]['amount_paid'] = money
        for split_row in split_rows:
            entry = dict(base_meta)
            entry.update(split_row)
            payment_log.append(entry)
    for prior in prior_rows:
        if not prior.get('received_by'):
            prior['received_by'] = _invoice_received_by(prior.get('payment') or payment)
        prior.pop('payment', None)
        payment_log.insert(0, prior)
    invoice_data['show_payment_log'] = True
    invoice_data['payment_log'] = payment_log

    try:
        duration_text = None
        if period and getattr(period, 'start_date', None) and getattr(period, 'end_date', None):
            start = period.start_date
            end = period.end_date
            days = (end - start).days
            if days <= 1:
                duration_text = '1 Day'
            elif 15 <= days <= 20:
                duration_text = f'{days} Days'
            else:
                year_diff = end.year - start.year
                month_diff = end.month - start.month
                day_diff = end.day - start.day
                total_months = year_diff * 12 + month_diff
                if day_diff < 0:
                    total_months -= 1
                if total_months <= 0 and days >= 28:
                    total_months = 1
                if total_months == 0:
                    duration_text = f'{days} Days' if days < 15 else '1 Month'
                elif total_months == 1:
                    duration_text = '1 Month'
                else:
                    duration_text = f'{total_months} Months'
        invoice_data['duration_label'] = duration_text or ''
    except Exception:
        invoice_data['duration_label'] = ''

    try:
        program_label = 'General Programme (GP)'
        if period:
            if getattr(period, 'program_type', '') == 'PP' or getattr(period, 'membership_type', '') == 'Personal Programme':
                program_label = 'Personal Programme (PP)'
        invoice_data['program_label'] = program_label
    except Exception:
        invoice_data['program_label'] = 'General Programme (GP)'

    # GymOWl Configuration → Term & Conditions + Template Size
    try:
        from members.models import GymTaxSettings
        tax_settings = GymTaxSettings.load()
        program_type = ''
        if period:
            program_type = (
                getattr(period, 'program_type', '')
                or (
                    'PP'
                    if getattr(period, 'membership_type', '') == 'Personal Programme'
                    else 'GP'
                )
            )
        invoice_data['terms_text'] = tax_settings.terms_for_program(program_type)
        invoice_data['template_size'] = tax_settings.template_size or GymTaxSettings.TEMPLATE_A4
        invoice_data['authorized_by'] = (gym.get('name') or gym.get('short_name') or '').strip()
    except Exception:
        invoice_data.setdefault('terms_text', '')
        invoice_data.setdefault('template_size', 'A4')
        invoice_data.setdefault('authorized_by', '')

    # Comments: staff free text on PaymentHistory.notes; humanize technical auto-stamps.
    from members.utils.client_notes import (
        INTERNAL_PAYMENT_NOTES,
        humanize_payment_notes,
        invoice_balance_lead,
        invoice_later_dues_note,
    )
    from members.utils.gymowl_notes import strip_gymowl_audit_notes

    raw_notes = strip_combined_internal_notes(strip_gymowl_audit_notes(payment.notes))
    comments = '' if raw_notes in INTERNAL_PAYMENT_NOTES else humanize_payment_notes(raw_notes)

    def _bill_of(row):
        return (row.invoice_number or '').strip() or f'{row.pk:03d}'

    if earlier_sale_payments:
        lead = invoice_balance_lead(_bill_of(earlier_sale_payments[0]))
        # collect_member_dues stamps its own balance note; replace with the lead.
        if (comments or '').lower().startswith('balance payment'):
            comments = lead
        else:
            comments = f'{lead}\n{comments}' if comments else lead
    if balance_mode == 'current' and later_sale_payments:
        later_bills = ', '.join(_bill_of(row) for row in later_sale_payments)
        note = invoice_later_dues_note(later_bills)
        comments = f'{comments}\n{note}' if comments else note
    invoice_data['comments'] = comments
    # Legacy key kept empty so old Remarks amount echo is not printed.
    invoice_data['remarks'] = ''

    # Plan / particulars rows — prefer PaymentInvoiceLine; else synthesize one row.
    from members.utils.invoice_lines import (
        context_rows_from_payment,
        ensure_single_line_for_payment,
        rack_list_total,
    )

    try:
        ensure_single_line_for_payment(payment)
    except Exception:
        pass
    sac_code = (gym.get('sac_code') or '').strip()
    stored_rows = context_rows_from_payment(
        payment, member_reg_no=member.reg_no or '', sac_code=sac_code
    )
    if stored_rows:
        invoice_data['invoice_lines'] = stored_rows
        # Multi-line: Selected Plans Total = sum of package rack rates when available.
        try:
            specs = []
            for line in payment.invoice_lines.select_related('package'):
                specs.append({'package': line.package, 'amount': line.amount})
            if len(specs) > 1:
                list_total = rack_list_total(specs, Decimal(str(display_amount or 0)))
                invoice_data['plans_total'] = f'{list_total:,.2f}'
        except Exception:
            pass
    elif not invoice_data.get('invoice_lines'):
        # Display-only fallback. Avoid live membership dates/package when a newer
        # sale/upgrade exists — that would reprint the upgrade onto an old bill.
        use_live_period = True
        if period is not None and getattr(payment, 'pk', None):
            try:
                use_live_period = not (
                    PaymentHistory.objects.filter(
                        period_id=period.pk,
                        pk__gt=payment.pk,
                        refers_to__isnull=True,
                        clears_payment__isnull=True,
                    )
                    .exclude(payment_type__in=('FREEZE', 'TRANSFER'))
                    .exists()
                )
            except Exception:
                use_live_period = True
        pkg = getattr(period, 'package', None) if (period and use_live_period) else None
        duration_cell = invoice_data.get('duration_label') or '' if use_live_period else ''
        sessions_cell = '—'
        plan_name = ''
        if pkg is not None:
            plan_name = (pkg.name or '').strip()
            unit = (pkg.duration_unit or 'MONTHS').upper()
            val = int(pkg.duration_value or 0)
            if unit == 'DAYS':
                duration_cell = f'{val} Day' if val == 1 else f'{val} Days'
            elif unit == 'WEEKS':
                duration_cell = f'{val} Week' if val == 1 else f'{val} Weeks'
            elif unit == 'MONTHS':
                duration_cell = f'{val} Month' if val == 1 else f'{val} Months'
            if getattr(pkg, 'session_limit', None) is not None:
                sessions_cell = str(pkg.session_limit)
        # Particulars = Reg / description only; Plan Name is a separate column (GymOWl).
        particulars_cell = invoice_data.get('particulars') or (
            f'Reg. No - {member.reg_no}' if member.reg_no else '—'
        )
        prog = invoice_data.get('program_label') or ''
        if use_live_period:
            start_cell = (
                period.start_date.strftime('%d-%m-%Y')
                if period and getattr(period, 'start_date', None)
                else ''
            )
            end_cell = (
                period.end_date.strftime('%d-%m-%Y')
                if period and getattr(period, 'end_date', None)
                else ''
            )
        else:
            start_cell = (
                payment.payment_date.strftime('%d-%m-%Y')
                if getattr(payment, 'payment_date', None)
                else ''
            )
            end_cell = ''
            plan_name = plan_name or (payment.get_payment_type_display() if payment.payment_type else '')
        sac_cell = sac_code or '—'
        if period and getattr(period, 'pk', None):
            plan_id_cell = str(period.pk)
        elif pkg is not None and getattr(pkg, 'pk', None):
            plan_id_cell = str(pkg.pk)
        else:
            plan_id_cell = '—'
        invoice_data['invoice_lines'] = [
            {
                'num': 1,
                'plan_id': plan_id_cell,
                'plan_name': plan_name or prog or '—',
                'particulars': particulars_cell,
                'duration': duration_cell or '—',
                'sessions': sessions_cell,
                'start_date': start_cell,
                'end_date': end_cell,
                'sac': sac_cell,
                'rate': invoice_data.get('rate') or '',
                'amount': invoice_data.get('amount') or '',
            }
        ]
    invoice_data['show_sessions_col'] = any(
        (line.get('sessions') not in (None, '', '—'))
        for line in (invoice_data.get('invoice_lines') or [])
    )
    invoice_data['show_dates_col'] = any(
        (line.get('start_date') or line.get('end_date'))
        for line in (invoice_data.get('invoice_lines') or [])
    )

    # Face totals for this bill. Payable = Amount Paid + Balance, and that
    # payable already includes GST. When tax is on, the GST inside it is
    # added to Discount so the payable figure stays the same.
    paid = Decimal(str(display_amount or 0))
    balance = max(Decimal('0'), Decimal(str(payment.rem_amount or 0)))
    face_surcharge = Decimal(str(getattr(payment, 'surcharge_amount', 0) or 0))
    later_total = sum(
        (Decimal(str(row.amount or 0)) for row in later_sale_payments), Decimal('0')
    )
    invoice_data['balance_mode'] = balance_mode
    invoice_data['balance_mode_differs'] = later_total > 0
    if is_refund:
        sale_total = list_price if list_price > 0 else paid
        if sale_total < paid + balance:
            sale_total = paid + balance
        face_discount = coupon_disc if coupon_disc > 0 else Decimal('0')
        payable = max(Decimal('0'), sale_total - face_discount + face_surcharge)
    else:
        # collect_member_dues zeroes the original's rem_amount, so dues collected
        # later are added back: to the balance (as on bill date) or to paid (current).
        if balance_mode == 'current':
            paid += later_total
        else:
            balance += later_total
        payable = paid + balance
        if earlier_sale_payments:
            # Balance receipt: the plan price was billed on the first receipt.
            sale_total = payable - face_surcharge
        else:
            sale_total = max(list_price, payable + coupon_disc - face_surcharge)
        # Coupon plus any price agreed below the plan rate.
        face_discount = sale_total + face_surcharge - payable

    def _inr(value):
        return f'{Decimal(str(value or 0)):,.2f}'

    invoice_data['grand_total'] = _inr(sale_total)
    invoice_data['discount_display'] = _inr(face_discount)
    invoice_data['surcharge_display'] = _inr(face_surcharge)
    invoice_data['payable_amount'] = _inr(payable)
    invoice_data['amount_paid'] = _inr(paid)
    invoice_data['balance_amount'] = _inr(balance)
    due = getattr(payment, 'rem_amount_due_date', None)
    if (not is_refund) and balance > 0 and due:
        invoice_data['due_date_display'] = due.strftime('%d-%m-%Y')
    else:
        invoice_data['due_date_display'] = ''
    invoice_data['gst_half_label'] = '0'

    lines = invoice_data.get('invoice_lines') or []
    if len(lines) == 1:
        lines[0]['plan_amount'] = invoice_data['grand_total']
    else:
        for line in lines:
            raw = str(line.get('amount') or '0').replace(',', '')
            try:
                line['plan_amount'] = _inr(Decimal(raw))
            except Exception:
                line['plan_amount'] = line.get('amount') or '0.00'

    # GymOWl face: Selected Plans Total = sum of the Plan Amount column.
    plans_sum = Decimal('0')
    for line in lines:
        try:
            plans_sum += Decimal(str(line.get('plan_amount') or '0').replace(',', ''))
        except Exception:
            pass
    invoice_data['selected_plans_total'] = _inr(plans_sum if lines else sale_total)

    return invoice_data


@login_required
def generate_invoice(request, pk, payment_pk):
    """Generate a professional invoice for a payment."""
    if not has_model_permission(request.user, 'PaymentHistory', 'invoice'):
        raise PermissionDenied("You do not have permission to view invoices.")

    from members.utils.whatsapp import is_renewal_invoice, whatsapp_api_ready

    payment = get_object_or_404(
        PaymentHistory.objects.select_related('member', 'period', 'period__package'),
        pk=payment_pk,
        member_id=pk,
    )
    member = payment.member
    invoice_data = _build_invoice_context(payment, _invoice_balance_mode(request))
    invoice_data['for_email'] = False
    invoice_data['show_comment'] = _invoice_show_comment(request)
    invoice_data['hide_comment'] = not invoice_data['show_comment']
    invoice_data['email_send_success'] = request.session.pop('invoice_email_sent', None)
    invoice_data['email_send_error'] = request.session.pop('invoice_email_error', None)
    invoice_data['whatsapp_send_success'] = request.session.pop('invoice_whatsapp_sent', None)
    invoice_data['whatsapp_send_error'] = request.session.pop('invoice_whatsapp_error', None)
    invoice_data['sms_send_success'] = request.session.pop('invoice_sms_sent', None)
    invoice_data['sms_send_error'] = request.session.pop('invoice_sms_error', None)
    invoice_data['whatsapp_api_ready'] = whatsapp_api_ready()
    invoice_data['member_phone'] = member.phone or ''
    from members.utils.invoice_sms import invoice_sms_kind_for_payment, latest_invoice_sms

    invoice_data['invoice_sms_kind'] = invoice_sms_kind_for_payment(payment)
    prior_sms = latest_invoice_sms(member, payment) if invoice_data['invoice_sms_kind'] else None
    invoice_data['invoice_sms_already_sent'] = prior_sms is not None
    invoice_data['invoice_sms_already_sent_at'] = (
        timezone.localtime(prior_sms.sent_at).strftime('%d-%m-%Y %H:%M')
        if prior_sms is not None and prior_sms.sent_at
        else ''
    )
    invoice_data['invoice_is_renewal'] = (
        False if payment.refers_to_id else is_renewal_invoice(member, payment)
    )
    invoice_data['offer_whatsapp'] = bool(
        request.session.pop('offer_invoice_whatsapp', False)
    )

    log_activity(
        user=request.user,
        action='Invoice Viewed',
        description=(
            f'Opened invoice {invoice_data.get("bill_no")} for payment #{payment.pk} '
            f'of member {member.name}'
        ),
        request=request,
        additional_data={
            'payment_id': payment.pk,
            'member_id': member.pk,
            'bill_no': invoice_data.get('bill_no'),
            'invoice_number': payment.invoice_number or '',
            'show_taxes': bool(invoice_data.get('show_taxes')),
        },
    )
    log_audit(
        model_name='PaymentHistory',
        object_id=payment.pk,
        action='VIEW',
        before_data=None,
        after_data={
            'bill_no': invoice_data.get('bill_no'),
            'invoice_number': payment.invoice_number or '',
        },
        user=request.user,
        request=request,
        reason='Invoice document opened',
    )
    template = (
        'members/payment_panel_invoice.html'
        if _wants_payment_panel(request)
        else 'members/invoice.html'
    )
    return render(request, template, invoice_data)


@login_required
def send_invoice_email(request, pk, payment_pk):
    """Email invoice to the member using CLIENT SMTP only."""
    if not has_model_permission(request.user, 'PaymentHistory', 'invoice'):
        raise PermissionDenied("You do not have permission to send invoices.")

    from django.template.loader import render_to_string
    from members.utils.mail import (
        send_invoice_email as send_via_client_mail,
        client_from_email,
        client_email_ready,
        friendly_client_smtp_error,
    )
    from members.utils.invoice_pdf import (
        invoice_html_to_pdf,
        member_rules_pdf_bytes,
        MEMBER_RULES_ATTACHMENT_NAME,
    )

    payment = get_object_or_404(PaymentHistory.objects, pk=payment_pk, member_id=pk)
    member = payment.member

    if not member.email:
        from members.utils.member_notify import _record_notify

        _record_notify(
            member=member,
            channel='email',
            kind='invoice',
            status='skipped',
            ref_key=str(payment.pk),
            recipient='',
            subject=f'Invoice #{payment.pk}',
            detail='no_valid_email',
            payment_id=payment.pk,
        )
        request.session['invoice_email_error'] = 'Member has no email address on file.'
        return redirect('members:generate_invoice', pk=pk, payment_pk=payment_pk)

    if not client_email_ready():
        request.session['invoice_email_error'] = (
            'Invoice email is not configured. On web set RESEND_API_KEY and '
            'RESEND_FROM_EMAIL (verified domain); on desk set CLIENT_EMAIL_* in .env.'
        )
        return redirect('members:generate_invoice', pk=pk, payment_pk=payment_pk)

    try:
        invoice_data = _build_invoice_context(payment, _invoice_balance_mode(request))
        invoice_data['for_email'] = True
        invoice_data['email_send_success'] = None
        invoice_data['email_send_error'] = None
        _apply_invoice_comment_choice(invoice_data, request)
        html_content = render_to_string('members/invoice_email.html', invoice_data, request=request)
        try:
            pdf_bytes = invoice_html_to_pdf(html_content)
        except Exception as e:
            logging.exception('Invoice PDF render failed: %s', e)
            request.session['invoice_email_error'] = (
                'Could not create the invoice PDF. Please try again.'
            )
            return redirect('members:generate_invoice', pk=pk, payment_pk=payment_pk)

        gym = invoice_data['gym']
        brand = gym['name']
        reply_email = client_from_email()
        subject = f'{brand} Invoice #{invoice_data["bill_no"]} — {member.name}'

        period_line = ''
        if invoice_data.get('start_date') and invoice_data.get('end_date'):
            period_line = f"Membership period: {invoice_data['start_date']} to {invoice_data['end_date']}\n"
        if invoice_data.get('duration_label'):
            period_line += f"Duration: {invoice_data['duration_label']}\n"
        if invoice_data.get('program_label'):
            period_line += f"Program: {invoice_data['program_label']}\n"

        contact_lines = []
        if gym.get('address'):
            contact_lines.append(gym['address'])
        if gym.get('contact'):
            contact_lines.append(f"Phone: {gym['contact']}")
        if reply_email:
            contact_lines.append(f"Email: {reply_email}")
        if gym.get('gstin'):
            contact_lines.append(f"GSTIN: {gym['gstin']}")
        contact_block = '\n'.join(contact_lines) if contact_lines else reply_email or brand

        rules_bytes = member_rules_pdf_bytes()
        rules_line = (
            "Also attached is our Member Rules & Regulations acknowledgement — "
            "please read and keep for your records.\n\n"
            if rules_bytes
            else ""
        )

        body = (
            f"Dear {member.name},\n\n"
            f"Thank you for choosing {brand}.\n\n"
            f"Please find your official invoice attached as a PDF for your records.\n"
            f"{rules_line}"
            f"Invoice summary\n"
            f"---------------\n"
            f"Invoice / Bill No: {invoice_data['bill_no']}\n"
            f"Registration No: {member.reg_no}\n"
            f"Amount: Rs {invoice_data['invoice_amount']}\n"
            f"Payment mode: {invoice_data['payment_mode']}\n"
            f"Invoice date: {invoice_data['invoice_date']}\n"
            f"{period_line}"
            f"\n"
            f"If you have any questions about this invoice, payments, or your membership, "
            f"feel free to contact us — we will be happy to help.\n\n"
            f"{brand}\n"
            f"{contact_block}\n\n"
            f"We look forward to supporting your fitness journey.\n"
            f"Warm regards,\n"
            f"Team {brand}\n"
        )
        filename = f'Invoice_{member.reg_no}_{payment.pk:03d}.pdf'
        attachments = [(filename, pdf_bytes, 'application/pdf')]
        if rules_bytes:
            attachments.append(
                (MEMBER_RULES_ATTACHMENT_NAME, rules_bytes, 'application/pdf')
            )
        else:
            logging.warning(
                'Member rules PDF missing at static/docs/SHG_Member_Rules_Acknowledgement.pdf; '
                'invoice sent without it.',
            )
        send_via_client_mail(
            subject=subject,
            body=body,
            to=[member.email],
            attachments=attachments,
            tags=['invoice'],
            metadata={
                'type': 'invoice',
                'member_id': member.pk,
                'reg_no': member.reg_no,
                'payment_id': payment.pk,
            },
        )
        from members.utils.member_notify import _record_notify

        _record_notify(
            member=member,
            channel='email',
            kind='invoice',
            status='sent',
            ref_key=str(payment.pk),
            recipient=member.email,
            subject=subject,
            payment_id=payment.pk,
        )
        log_activity(
            user=request.user,
            action='Invoice Emailed',
            description=f'Sent invoice for payment #{payment.pk} to {member.email}',
            request=request,
        )
        request.session['invoice_email_sent'] = member.email
        request.session.pop('invoice_email_error', None)
    except Exception as e:
        logging.exception('Failed to send invoice email: %s', e)
        from members.utils.member_notify import _record_notify

        _record_notify(
            member=member,
            channel='email',
            kind='invoice',
            status='failed',
            ref_key=str(payment.pk),
            recipient=member.email or '',
            subject=f'Invoice #{payment.pk}',
            detail=str(e)[:4000],
            payment_id=payment.pk,
        )
        request.session['invoice_email_error'] = (
            f'Failed to send invoice email ({friendly_client_smtp_error(e)}).'
        )

    back = reverse('members:generate_invoice', args=[pk, payment_pk])
    if _invoice_balance_mode(request) == 'current':
        back += '?balance=current'
    return redirect(back)


@login_required
@require_POST
def send_invoice_whatsapp(request, pk, payment_pk):
    """Send invoice PDF via WhatsApp Cloud API (welcome or renewal template)."""
    if not has_model_permission(request.user, 'PaymentHistory', 'invoice'):
        raise PermissionDenied('You do not have permission to send invoices.')

    from django.template.loader import render_to_string
    from members.utils.invoice_pdf import invoice_html_to_pdf
    from members.utils.whatsapp import send_invoice_whatsapp as send_wa_invoice, whatsapp_api_ready

    payment = get_object_or_404(PaymentHistory.objects, pk=payment_pk, member_id=pk)
    member = payment.member
    redirect_to = reverse('members:generate_invoice', args=[pk, payment_pk])
    if _invoice_balance_mode(request) == 'current':
        redirect_to += '?balance=current'

    if payment.refers_to_id:
        request.session['invoice_whatsapp_error'] = (
            'WhatsApp invoice is for payments only, not refund receipts.'
        )
        return redirect(redirect_to)

    if not member.phone:
        request.session['invoice_whatsapp_error'] = 'Member has no phone number on file.'
        return redirect(redirect_to)

    if not whatsapp_api_ready():
        request.session['invoice_whatsapp_error'] = (
            'WhatsApp API is not ready. Set WHATSAPP_ENABLED and WHATSAPP_ACCESS_TOKEN in .env.'
        )
        return redirect(redirect_to)

    try:
        invoice_data = _build_invoice_context(payment, _invoice_balance_mode(request))
        invoice_data['for_email'] = True
        invoice_data['email_send_success'] = None
        invoice_data['email_send_error'] = None
        _apply_invoice_comment_choice(invoice_data, request)
        html_content = render_to_string('members/invoice_email.html', invoice_data, request=request)
        try:
            pdf_bytes = invoice_html_to_pdf(html_content)
        except Exception as e:
            logging.exception('Invoice PDF render failed (WhatsApp): %s', e)
            request.session['invoice_whatsapp_error'] = (
                'Could not create the invoice PDF. Please try again.'
            )
            return redirect(redirect_to)

        period_label = 'your membership period'
        if invoice_data.get('start_date') and invoice_data.get('end_date'):
            period_label = f"{invoice_data['start_date']} to {invoice_data['end_date']}"
            if invoice_data.get('duration_label'):
                period_label = f"{period_label} ({invoice_data['duration_label']})"

        amount_label = f"Rs {invoice_data['invoice_amount']}"
        filename = f'Invoice_{member.reg_no}_{payment.pk:03d}.pdf'
        result = send_wa_invoice(
            member,
            payment,
            pdf_bytes,
            bill_no=str(invoice_data['bill_no']),
            amount_label=amount_label,
            period_label=period_label,
            filename=filename,
        )
        if result.ok:
            log_activity(
                user=request.user,
                action='Invoice WhatsApp',
                description=(
                    f'Sent WhatsApp invoice for payment #{payment.pk} to '
                    f'{member.name} ({member.phone})'
                ),
                request=request,
            )
            request.session['invoice_whatsapp_sent'] = result.message
            request.session.pop('invoice_whatsapp_error', None)
        else:
            request.session['invoice_whatsapp_error'] = result.message
            request.session.pop('invoice_whatsapp_sent', None)
    except Exception as e:
        logging.exception('Failed to send invoice WhatsApp: %s', e)
        request.session['invoice_whatsapp_error'] = (
            'Could not send the WhatsApp invoice. Please try again.'
        )

    return redirect(redirect_to)


@login_required
@require_POST
def send_invoice_sms(request, pk, payment_pk):
    """Send the payment SMS for this invoice, with the public invoice link."""
    if not has_model_permission(request.user, 'PaymentHistory', 'invoice'):
        raise PermissionDenied('You do not have permission to send invoices.')

    from members.utils.invoice_sms import (
        invoice_sms_kind_for_payment,
        send_invoice_payment_sms,
    )
    from members.utils.member_notify import _record_notify
    from members.models import MemberNotifyLog

    payment = get_object_or_404(
        PaymentHistory.objects.select_related('member', 'period', 'period__package'),
        pk=payment_pk,
        member_id=pk,
    )
    member = payment.member
    redirect_to = reverse('members:generate_invoice', args=[pk, payment_pk])
    if _invoice_balance_mode(request) == 'current':
        redirect_to += '?balance=current'

    kind = invoice_sms_kind_for_payment(payment)
    if not kind:
        request.session['invoice_sms_error'] = (
            'SMS invoice is for membership payments only, not refunds or fee receipts.'
        )
        return redirect(redirect_to)

    if not (member.phone or '').strip():
        request.session['invoice_sms_error'] = 'Member has no phone number on file.'
        return redirect(redirect_to)

    resend = (request.POST.get('confirm_resend') or '') == '1'
    result = send_invoice_payment_sms(member, payment, resend=resend)
    if result.ok:
        _record_notify(
            member=member,
            channel=MemberNotifyLog.CHANNEL_SMS,
            kind=kind,
            status=MemberNotifyLog.STATUS_SENT,
            ref_key=str(payment.pk),
            recipient=member.phone or '',
            detail=getattr(result, 'batch_id', '') or 'desk_invoice_sms',
            payment_id=payment.pk,
            membership_id=payment.period_id,
        )
        log_activity(
            user=request.user,
            action='Invoice SMS',
            description=(
                f'Sent invoice SMS for payment #{payment.pk} to '
                f'{member.name} ({member.phone})'
            ),
            request=request,
        )
        request.session['invoice_sms_sent'] = member.phone
        request.session.pop('invoice_sms_error', None)
        return redirect(redirect_to)

    reason = result.reason or 'send_failed'
    if result.skipped or reason in {
        'sms_gate_off',
        'no_phone',
        'not_on_allowlist',
        'textbee_unconfigured',
        'already_sent',
        'unsupported',
        'empty_body',
    }:
        _record_notify(
            member=member,
            channel=MemberNotifyLog.CHANNEL_SMS,
            kind=kind,
            status=MemberNotifyLog.STATUS_SKIPPED,
            ref_key=str(payment.pk),
            recipient=member.phone or '',
            detail=reason,
            payment_id=payment.pk,
            membership_id=payment.period_id,
        )
    else:
        _record_notify(
            member=member,
            channel=MemberNotifyLog.CHANNEL_SMS,
            kind=kind,
            status=MemberNotifyLog.STATUS_FAILED,
            ref_key=str(payment.pk),
            recipient=member.phone or '',
            detail=reason,
            payment_id=payment.pk,
            membership_id=payment.period_id,
        )

    friendly = {
        'sms_gate_off': 'SMS is turned off in Configuration, so this invoice SMS was not sent.',
        'no_phone': 'Member has no phone number on file.',
        'not_on_allowlist': 'SMS is not live for this number yet, so the invoice SMS was not sent.',
        'textbee_unconfigured': 'The SMS gateway is not set up, so the invoice SMS was not sent.',
        'already_sent': 'This invoice SMS was already sent. Confirm if you want to send it again.',
        'unsupported': 'SMS invoice is for membership payments only, not refunds or fee receipts.',
        'empty_body': 'Could not build the invoice SMS. Please try again.',
    }.get(reason, 'Could not send the invoice SMS. Please try again.')
    request.session['invoice_sms_error'] = friendly
    request.session.pop('invoice_sms_sent', None)
    return redirect(redirect_to)


def _body_snapshot_from_cleaned(cleaned: dict) -> dict:
    return {
        'age': cleaned['age'],
        'sex': cleaned['sex'],
        'height_cm': float(cleaned['height_cm']),
        'weight_kg': float(cleaned['weight_kg']),
        'goal': cleaned['goal'],
        'activity_level': cleaned['activity_level'],
        'workouts_per_week': cleaned['workouts_per_week'],
        'equipment': cleaned['equipment'],
        'diet_preference': cleaned['diet_preference'],
        'injuries_notes': cleaned.get('injuries_notes') or '',
    }


def _member_plan_generate_for_kind(request, pk, *, kind: str):
    """Collect body inputs, compute macros, generate AI workout or diet plan."""
    from members.plan_math import compute_health_targets, SOURCES, DISCLAIMER
    from members import groq_plans as groq_plans_mod

    if kind not in (MemberPlan.KIND_WORKOUT, MemberPlan.KIND_DIET):
        kind = MemberPlan.KIND_WORKOUT

    member = get_object_or_404(Member.objects, pk=pk)
    can_generate = has_model_permission(request.user, 'MemberPlan', 'generate')
    # GymOWl Diet Plan.assign / workout assign maps to MemberPlan.change
    can_assign = has_model_permission(request.user, 'MemberPlan', 'change')
    can_view = has_model_permission(request.user, 'MemberPlan', 'view')
    if not (can_generate or can_assign or can_view):
        raise PermissionDenied('You do not have permission to access member plans.')

    profile = MemberBodyProfile.objects.filter(member=member).first()
    kind_filter = (
        [MemberPlan.KIND_WORKOUT, MemberPlan.KIND_COMBINED]
        if kind == MemberPlan.KIND_WORKOUT
        else [MemberPlan.KIND_DIET, MemberPlan.KIND_COMBINED]
    )
    recent_plans = MemberPlan.objects.filter(member=member, kind__in=kind_filter)[:10]
    online = groq_plans_mod.check_internet()
    groq_configured = bool((getattr(settings, 'GROQ_API_KEY', None) or '').strip())
    plan_api_configured = groq_configured
    plan_error = None
    health_preview = None
    generate_fn = (
        groq_plans_mod.generate_workout_plan_content
        if kind == MemberPlan.KIND_WORKOUT
        else groq_plans_mod.generate_diet_plan_content
    )
    kind_label = 'Workout' if kind == MemberPlan.KIND_WORKOUT else 'Diet'

    if request.method == 'POST':
        if not (can_generate or can_assign):
            raise PermissionDenied('You do not have permission to generate or assign member plans.')
        form = MemberBodyProfileForm(request.POST, instance=profile)
        if form.is_valid():
            body = _body_snapshot_from_cleaned(form.cleaned_data)
            health_preview = compute_health_targets(
                age=body['age'],
                sex=body['sex'],
                height_cm=body['height_cm'],
                weight_kg=body['weight_kg'],
                goal=body['goal'],
                activity_level=body['activity_level'],
            )
            try:
                plan_json, model_used = generate_fn(
                    member_name=member.name,
                    body=body,
                    health_targets=health_preview,
                )
            except groq_plans_mod.PlanError as exc:
                plan_error = {'code': exc.code, 'message': exc.message}
            else:
                body_profile = form.save(commit=False)
                body_profile.member = member
                body_profile.save()
                plan = MemberPlan.objects.create(
                    member=member,
                    kind=kind,
                    body_snapshot=body,
                    health_targets=health_preview,
                    plan_json=plan_json,
                    calories=health_preview['calories'],
                    protein_g=health_preview['protein_g'],
                    carbs_g=health_preview['carbs_g'],
                    fat_g=health_preview['fat_g'],
                    groq_model=model_used,
                    created_by=request.user,
                )
                log_audit(
                    model_name='MemberPlan',
                    object_id=plan.pk,
                    action='CREATE',
                    before_data=None,
                    after_data={
                        'member_id': member.pk,
                        'member_reg_no': member.reg_no,
                        'member_name': member.name,
                        'kind': kind,
                        'calories': plan.calories,
                        'protein_g': plan.protein_g,
                        'carbs_g': plan.carbs_g,
                        'fat_g': plan.fat_g,
                        'goal': body.get('goal'),
                        'diet_preference': body.get('diet_preference'),
                        'workouts_per_week': body.get('workouts_per_week'),
                    },
                    user=request.user,
                    request=request,
                    reason=f'Generated {kind} plan for {member.reg_no} - {member.name}',
                )
                log_activity(
                    user=request.user,
                    action=f'{kind_label} Plan Generated',
                    description=f'Generated {kind} plan #{plan.pk} for {member.name}',
                    request=request,
                )
                messages.success(request, f'{kind_label} plan generated and saved.')
                return redirect('members:member_plan_detail', pk=member.pk, plan_pk=plan.pk)
        else:
            plan_error = {
                'code': 'validation',
                'message': 'Please correct the highlighted fields and try again.',
            }
    else:
        form = MemberBodyProfileForm(instance=profile)
        if profile:
            health_preview = compute_health_targets(
                age=profile.age,
                sex=profile.sex,
                height_cm=profile.height_cm,
                weight_kg=profile.weight_kg,
                goal=profile.goal,
                activity_level=profile.activity_level,
            )

    return render(request, 'members/member_plan_generate.html', {
        'member': member,
        'form': form,
        'plan_kind': kind,
        'kind_label': kind_label,
        'online': online,
        'plan_api_configured': plan_api_configured,
        'can_generate': can_generate,
        'plan_error': plan_error,
        'health_preview': health_preview,
        'sources': SOURCES,
        'disclaimer': DISCLAIMER,
        'recent_plans': recent_plans,
    })


@login_required
def member_plan_generate(request, pk):
    """Generate a workout-only AI plan."""
    return _member_plan_generate_for_kind(request, pk, kind=MemberPlan.KIND_WORKOUT)


@login_required
def member_diet_generate(request, pk):
    """Generate a diet-only AI plan."""
    return _member_plan_generate_for_kind(request, pk, kind=MemberPlan.KIND_DIET)


@login_required
def member_plan_detail(request, pk, plan_pk):
    """View a saved member plan (works offline)."""
    from members.plan_math import SOURCES, DISCLAIMER
    from members.utils.plan_export import build_full_plan_text, normalize_plan_content, whatsapp_chat_url
    from gym_manager.brand import brand_context

    if not has_model_permission(request.user, 'MemberPlan', 'view'):
        raise PermissionDenied('You do not have permission to view member plans.')

    member = get_object_or_404(Member.objects, pk=pk)
    plan = get_object_or_404(MemberPlan, pk=plan_pk, member_id=pk)
    health = plan.health_targets or {}
    gym = brand_context()
    gym_label = gym.get('name') or gym.get('short_name') or 'SHG'
    generate_url_name = (
        'members:member_diet_generate'
        if plan.kind == MemberPlan.KIND_DIET
        else 'members:member_plan_generate'
    )
    return render(request, 'members/member_plan_detail.html', {
        'member': member,
        'plan': plan,
        'health': health,
        'plan_content': normalize_plan_content(plan.plan_json or {}),
        'sources': SOURCES,
        'disclaimer': health.get('disclaimer') or DISCLAIMER,
        'can_generate': has_model_permission(request.user, 'MemberPlan', 'generate'),
        'can_email': has_model_permission(request.user, 'MemberPlan', 'email'),
        'whatsapp_url': whatsapp_chat_url(member.phone),
        'full_plan_text': build_full_plan_text(member=member, plan=plan, gym_name=gym_label),
        'email_send_success': request.session.pop('plan_email_sent', None),
        'email_send_error': request.session.pop('plan_email_error', None),
        'generate_url_name': generate_url_name,
        'is_legacy_combined': plan.kind == MemberPlan.KIND_COMBINED,
    })


def _render_plan_pdf_bytes(request, member, plan) -> bytes:
    from django.template.loader import render_to_string
    from members.plan_math import SOURCES, DISCLAIMER
    from members.utils.invoice_pdf import html_to_pdf, logo_data_uri, sanitize_html_for_pdf
    from gym_manager.brand import brand_context

    from members.utils.plan_export import normalize_plan_content

    gym = brand_context()
    health = plan.health_targets or {}
    html = render_to_string(
        'members/member_plan_pdf.html',
        {
            'member': member,
            'plan': plan,
            'health': health,
            'plan_content': normalize_plan_content(plan.plan_json or {}),
            'sources': SOURCES,
            'disclaimer': health.get('disclaimer') or DISCLAIMER,
            'gym': gym,
            'logo_data_uri': logo_data_uri(gym.get('logo') or ''),
        },
        request=request,
    )
    return html_to_pdf(sanitize_html_for_pdf(html))


@login_required
def member_plan_pdf(request, pk, plan_pk):
    """Download plan as PDF (desk may share with member — not an Excel/report export)."""
    if not has_model_permission(request.user, 'MemberPlan', 'view'):
        raise PermissionDenied('You do not have permission to download member plans.')

    from members.utils.plan_export import plan_pdf_filename

    member = get_object_or_404(Member.objects, pk=pk)
    plan = get_object_or_404(MemberPlan, pk=plan_pk, member_id=pk)
    try:
        pdf_bytes = _render_plan_pdf_bytes(request, member, plan)
    except Exception as e:
        logging.exception('Plan PDF render failed: %s', e)
        messages.error(request, 'Could not create the PDF. Please try again.')
        return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)

    log_audit(
        model_name='MemberPlan',
        object_id=plan.pk,
        action='EXPORT',
        before_data=None,
        after_data={
            'format': 'pdf',
            'member_id': member.pk,
            'member_reg_no': member.reg_no,
            'member_name': member.name,
        },
        user=request.user,
        request=request,
        reason=f'Downloaded PDF for plan #{plan.pk}',
    )
    log_activity(
        user=request.user,
        action='Member Plan PDF Downloaded',
        description=f'Downloaded PDF for plan #{plan.pk} of {member.name}',
        request=request,
    )
    from members.utils.http_download import mark_file_download

    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{plan_pdf_filename(member, plan)}"'
    mark_file_download(response, request)
    return response


@login_required
def member_plan_docx(request, pk, plan_pk):
    """Download plan as Word (.docx) — same gate as PDF (MemberPlan.view)."""
    if not has_model_permission(request.user, 'MemberPlan', 'view'):
        raise PermissionDenied('You do not have permission to download member plans.')

    from members.utils.plan_export import build_plan_docx_bytes, plan_docx_filename
    from gym_manager.brand import brand_context

    member = get_object_or_404(Member.objects, pk=pk)
    plan = get_object_or_404(MemberPlan, pk=plan_pk, member_id=pk)
    gym = brand_context()
    try:
        docx_bytes = build_plan_docx_bytes(
            member=member,
            plan=plan,
            gym_name=gym.get('name') or gym.get('short_name') or 'SHG',
        )
    except Exception:
        logging.exception('Plan DOCX render failed')
        messages.error(request, 'Could not create Word file. Please try again.')
        return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)

    log_audit(
        model_name='MemberPlan',
        object_id=plan.pk,
        action='EXPORT',
        before_data=None,
        after_data={
            'format': 'docx',
            'member_id': member.pk,
            'member_reg_no': member.reg_no,
            'member_name': member.name,
        },
        user=request.user,
        request=request,
        reason=f'Downloaded Word file for plan #{plan.pk}',
    )
    log_activity(
        user=request.user,
        action='Member Plan DOCX Downloaded',
        description=f'Downloaded DOCX for plan #{plan.pk} of {member.name}',
        request=request,
    )
    from members.utils.http_download import mark_file_download

    response = HttpResponse(
        docx_bytes,
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    response['Content-Disposition'] = f'attachment; filename="{plan_docx_filename(member, plan)}"'
    mark_file_download(response, request)
    return response


@login_required
def member_plan_email(request, pk, plan_pk):
    """Email plan PDF to the member via client SMTP."""
    if not has_model_permission(request.user, 'MemberPlan', 'email'):
        raise PermissionDenied('You do not have permission to email member plans.')

    from members.utils.mail import send_client_email_message, client_from_email, client_email_ready
    from members.utils.plan_export import plan_pdf_filename
    from gym_manager.brand import brand_context

    member = get_object_or_404(Member.objects, pk=pk)
    plan = get_object_or_404(MemberPlan, pk=plan_pk, member_id=pk)

    if request.method != 'POST':
        return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)

    if not member.email:
        from members.utils.member_notify import _record_notify

        _record_notify(
            member=member,
            channel='email',
            kind='plan',
            status='skipped',
            ref_key=str(plan.pk),
            recipient='',
            subject=f'Fitness plan #{plan.pk}',
            detail='no_valid_email',
        )
        request.session['plan_email_error'] = 'Member has no email address on file.'
        return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)

    if not client_email_ready():
        request.session['plan_email_error'] = (
            'Client email is not configured. On web set RESEND_API_KEY; '
            'on desk set CLIENT_EMAIL_* in .env.'
        )
        return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)

    gym = brand_context()
    brand = gym.get('name') or 'Gym'
    try:
        pdf_bytes = _render_plan_pdf_bytes(request, member, plan)
    except Exception as e:
        logging.exception('Plan PDF render failed while emailing: %s', e)
        request.session['plan_email_error'] = (
            'Could not create the PDF attachment. The plan is still saved — please try emailing again.'
        )
        return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)

    try:
        subject = f'{brand} Fitness Plan — {member.name} ({member.reg_no})'
        body = (
            f'Hi {member.name},\n\n'
            f'Please find your fitness plan from {brand} attached as a PDF.\n\n'
            f'Goal calories: {plan.calories} kcal/day\n'
            f'Protein: {plan.protein_g} g · Carbs: {plan.carbs_g} g · Fat: {plan.fat_g} g\n\n'
            'These figures are estimates and not medical advice.\n\n'
        )
        if gym.get('contact'):
            body += f"Phone: {gym['contact']}\n"
        if client_from_email():
            body += f"Email: {client_from_email()}\n"
        body += f'\n— {brand}\n'

        send_client_email_message(
            subject=subject,
            body=body,
            to=[member.email],
            attachments=[(plan_pdf_filename(member, plan), pdf_bytes, 'application/pdf')],
            cc_gym=False,
            tags=['plan'],
            metadata={
                'type': 'plan',
                'member_id': member.pk,
                'reg_no': member.reg_no,
                'plan_id': plan.pk,
            },
        )
        from members.utils.member_notify import _record_notify

        _record_notify(
            member=member,
            channel='email',
            kind='plan',
            status='sent',
            ref_key=str(plan.pk),
            recipient=member.email,
            subject=subject,
        )
        plan.emailed_at = timezone.now()
        plan.save(update_fields=['emailed_at'])
        log_audit(
            model_name='MemberPlan',
            object_id=plan.pk,
            action='UPDATE',
            before_data={'emailed_at': None},
            after_data={
                'emailed_at': plan.emailed_at.isoformat(),
                'email_to': member.email,
                'member_id': member.pk,
                'member_reg_no': member.reg_no,
                'member_name': member.name,
                'format': 'pdf',
            },
            user=request.user,
            request=request,
            reason=f'Emailed plan PDF to {member.email}',
        )
        log_activity(
            user=request.user,
            action='Member Plan Emailed',
            description=f'Sent plan #{plan.pk} PDF to {member.email}',
            request=request,
        )
        request.session['plan_email_sent'] = member.email
        request.session.pop('plan_email_error', None)
    except Exception as e:
        logging.exception('Failed to email member plan: %s', e)
        from members.utils.member_notify import _record_notify

        _record_notify(
            member=member,
            channel='email',
            kind='plan',
            status='failed',
            ref_key=str(plan.pk),
            recipient=member.email or '',
            subject=f'Fitness plan #{plan.pk}',
            detail=str(e)[:4000],
        )
        request.session['plan_email_error'] = (
            'Could not send the email. The plan is still saved — please check email settings and try again.'
        )

    return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)


def _bulk_email_list_url_name(page_type):
    if page_type == 'active':
        return 'members:active_members'
    if page_type == 'renewal':
        return 'members:renewal_members'
    if page_type == 'expired':
        return 'members:expired_members'
    if page_type == 'outstanding':
        return 'members:incomplete_info_members'
    return 'members:member_list'


def _bulk_email_page_label(page_type):
    labels = {
        'active': 'Active members',
        'renewal': 'Due for renewal',
        'expired': 'Expired members',
        'outstanding': 'Incomplete info',
    }
    return labels.get(page_type) or 'All members'


def _filtered_members_for_bulk_email(get_params, page_type=None):
    """
    Rebuild the Members Directory filtered queryset (unpaginated).
    Mirrors MemberListView base filters + django-filter.
    """
    from django.http import QueryDict

    if isinstance(get_params, QueryDict):
        params = get_params.copy()
    else:
        params = QueryDict('', mutable=True)
        params.update(get_params or {})

    page_type = page_type or params.get('page_type') or params.get('status') or None

    if page_type == 'renewal' and 'months' not in params:
        params['months'] = '2'

    queryset = Member.objects.all()
    sort_by = params.get('sort')
    if member_list_needs_annotations(page_type, sort_by):
        queryset = queryset.annotate(**get_member_list_annotations())
    filters = get_member_list_queryset_filters(page_type, params.get('months'))
    if filters:
        queryset = queryset.filter(**filters)

    if page_type == 'renewal':
        filterset_class = DueRenewalMemberFilter
    elif page_type == 'expired':
        filterset_class = ExpiredMemberFilter
    elif page_type == 'active':
        filterset_class = ActiveMemberFilter
    else:
        filterset_class = MemberFilter

    return filterset_class(params, queryset=queryset).qs, page_type


def _collect_bulk_bcc_emails(members_qs):
    """Return (deduped_emails, skipped_without_email_count, with_email_member_count)."""
    seen = set()
    emails = []
    skipped = 0
    with_email = 0
    for raw in members_qs.values_list('email', flat=True).iterator():
        value = (raw or '').strip().lower()
        if not value or '@' not in value:
            skipped += 1
            continue
        with_email += 1
        if value in seen:
            continue
        seen.add(value)
        emails.append(value)
    return emails, skipped, with_email


@login_required
def bulk_bcc_email(request):
    """Compose and send a bulk BCC announcement to the filtered member audience."""
    if not has_model_permission(request.user, 'Member', 'bulk_email'):
        raise PermissionDenied('You do not have permission to send bulk member emails.')

    from django.http import QueryDict
    from members.utils.mail import (
        client_from_email,
        client_email_ready,
        send_client_bcc_batches,
        BULK_BCC_BATCH_SIZE,
    )

    if request.method == 'POST':
        audience_qs = request.POST.get('audience_qs', '')
        get_params = QueryDict(audience_qs)
        page_type = request.POST.get('page_type') or get_params.get('page_type') or get_params.get('status')
        form = BulkBccEmailForm(request.POST)
    else:
        get_params = request.GET
        page_type = request.GET.get('page_type') or request.GET.get('status')
        form = BulkBccEmailForm()

    members_qs, page_type = _filtered_members_for_bulk_email(get_params, page_type)
    total_members = members_qs.count()
    bcc_emails, skipped_no_email, with_email_count = _collect_bulk_bcc_emails(members_qs)
    unique_email_count = len(bcc_emails)

    preserved = get_params.copy() if hasattr(get_params, 'copy') else QueryDict(str(get_params))
    for key in ('page', 'page_type', 'status'):
        if key in preserved:
            del preserved[key]
    audience_qs = preserved.urlencode()
    back_url = reverse(_bulk_email_list_url_name(page_type))
    if audience_qs:
        back_url = f'{back_url}?{audience_qs}'

    smtp_ready = client_email_ready()

    if request.method == 'POST' and form.is_valid():
        if request.POST.get('confirm') != '1':
            messages.error(request, 'Please confirm before sending.')
        elif not smtp_ready:
            messages.error(
                request,
                'Client email is not configured. On web set RESEND_API_KEY; '
                'on desk set CLIENT_EMAIL_* in .env.',
            )
        elif unique_email_count == 0:
            messages.error(request, 'No members with email in this selection.')
        else:
            result = send_client_bcc_batches(
                subject=form.cleaned_data['subject'],
                body=form.cleaned_data['body'],
                bcc_emails=bcc_emails,
            )
            from members.utils.member_notify import _record_notify

            bulk_subject = form.cleaned_data['subject']
            if result.get('error') and result.get('sent_count', 0) == 0:
                bulk_status = 'failed'
            elif result.get('error'):
                bulk_status = 'failed'
            else:
                bulk_status = 'sent'
            _record_notify(
                member=None,
                channel='email',
                kind='bulk',
                status=bulk_status,
                recipient=f'{result.get("sent_count", 0)} members',
                subject=bulk_subject,
                detail=(
                    f"sent {result.get('sent_count', 0)} of {unique_email_count}; "
                    f"skipped {skipped_no_email} without email"
                    + (f"; {result.get('error')}" if result.get('error') else '')
                ),
            )
            audit_payload = {
                'subject': form.cleaned_data['subject'],
                'page_type': page_type or 'all',
                'audience_total': total_members,
                'with_email': with_email_count,
                'unique_bcc': unique_email_count,
                'skipped_no_email': skipped_no_email,
                'sent_count': result.get('sent_count', 0),
                'batch_count': result.get('batch_count', 0),
                'failed_at_batch': result.get('failed_at_batch'),
                'batch_size': BULK_BCC_BATCH_SIZE,
            }
            log_audit(
                model_name='Member',
                object_id='bulk',
                action='EXPORT',
                before_data=None,
                after_data=audit_payload,
                user=request.user,
                request=request,
                reason=f"Bulk BCC email: {form.cleaned_data['subject'][:120]}",
            )
            log_activity(
                user=request.user,
                action='Bulk BCC Email',
                description=(
                    f"Subject “{form.cleaned_data['subject'][:80]}” — "
                    f"sent {result.get('sent_count', 0)} of {unique_email_count} "
                    f"({_bulk_email_page_label(page_type)}; skipped {skipped_no_email} without email)"
                ),
                request=request,
                additional_data={
                    'sent_count': result.get('sent_count', 0),
                    'unique_bcc': unique_email_count,
                    'skipped_no_email': skipped_no_email,
                    'page_type': page_type or 'all',
                },
            )
            if result.get('error') and result.get('sent_count', 0) == 0:
                messages.error(request, result['error'])
            elif result.get('error'):
                messages.warning(
                    request,
                    f"Sent to {result['sent_count']} members; remaining batches failed. "
                    f"{result['error']}",
                )
                return redirect(back_url)
            else:
                messages.success(
                    request,
                    f"Email sent via BCC to {result['sent_count']} address"
                    f"{'' if result['sent_count'] == 1 else 'es'} "
                    f"({result['batch_count']} batch"
                    f"{'' if result['batch_count'] == 1 else 'es'}). "
                    f"Skipped {skipped_no_email} member"
                    f"{'' if skipped_no_email == 1 else 's'} without email.",
                )
                return redirect(back_url)

    sample_with_email = list(
        members_qs.exclude(email__isnull=True)
        .exclude(email='')
        .order_by('name')
        .values('name', 'reg_no', 'email')[:12]
    )
    sample_without_email = list(
        members_qs.filter(Q(email__isnull=True) | Q(email=''))
        .order_by('name')
        .values('name', 'reg_no')[:12]
    )

    return render(request, 'members/bulk_bcc_email.html', {
        'form': form,
        'page_type': page_type,
        'page_label': _bulk_email_page_label(page_type),
        'audience_qs': audience_qs,
        'back_url': back_url,
        'total_members': total_members,
        'with_email_count': with_email_count,
        'unique_email_count': unique_email_count,
        'skipped_no_email': skipped_no_email,
        'batch_size': BULK_BCC_BATCH_SIZE,
        'smtp_ready': smtp_ready,
        'from_email': client_from_email(),
        'sample_with_email': sample_with_email,
        'sample_without_email': sample_without_email,
    })

