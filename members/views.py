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
from django.views.decorators.http import require_POST
from django.http import HttpResponse, HttpResponseRedirect
from django.urls import reverse_lazy, reverse
from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.core.exceptions import PermissionDenied
from django.contrib.auth.mixins import LoginRequiredMixin
from django_filters.views import FilterView
from members.utils.mail import send_system_mail
from django.db.models import (
    Sum, Avg, Count, F, Func, Value, IntegerField, Prefetch, Min, Max,
    OuterRef, Subquery, Q, DateField, DecimalField, ExpressionWrapper,
    Case, When, Exists
)
from django.db.models.functions import TruncMonth, Substr, Length, Cast, Coalesce, Least, Replace
from django.views.generic import DetailView, CreateView, UpdateView, DeleteView

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill
from openpyxl.utils import get_column_letter
from dateutil.relativedelta import relativedelta

from .models import Member, MemberMembership, PaymentHistory, BackupEvent, AuditLog, ActivityLog, Role, UserRole, PermissionMatrix, MemberBodyProfile, MemberPlan
from .forms import MemberForm, PaymentHistoryForm, RenewalForm, PaymentRefundForm, EditMembershipForm, TransferMembershipForm, MemberBodyProfileForm, BulkBccEmailForm
from .filters import MemberFilter, DueRenewalMemberFilter, ExpiredMemberFilter, ActiveMemberFilter
from members import excel_utils as members_utils
from members.utils.email_helpers import get_admin_emails, get_backup_emails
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
from .enhanced_permissions import has_model_permission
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
    template_name = 'members/member_detail.html'
    context_object_name = 'member'
    login_url = '/accounts/login/'  # Redirect to custom login page

    def dispatch(self, request, *args, **kwargs):
        if not has_model_permission(request.user, 'Member', 'view'):
            raise PermissionDenied("You do not have permission to view members.")
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .prefetch_related(
                Prefetch(
                    'memberships',
                    queryset=MemberMembership.objects.select_related('assigned_trainer').order_by(
                        '-end_date', '-pk'
                    ),
                ),
                Prefetch('payments', queryset=PaymentHistory.objects.order_by('payment_date', 'pk')),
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
        from members.utils.punch_ingest import member_has_active_membership, verify_label

        recent_punches = list(
            PunchLog.objects.filter(member=self.object)
            .order_by('-punched_at')[:20]
        )
        for punch in recent_punches:
            punch.verify_label = verify_label(punch.verify_type)

        attendance_calendar = build_attendance_calendar(self.object, days=30, today=today)

        context['recent_attendance'] = recent_attendance
        context['recent_punches'] = recent_punches
        context['attendance_calendar'] = attendance_calendar
        context['device_pin'] = self.object.terminal_pin
        context['membership_active_today'] = member_has_active_membership(self.object, today)
        context['attendance_present_month'] = present_this_month
        context['attendance_absent_month'] = absent_this_month
        context['attendance_period'] = attendance_period
        context['can_view_attendance'] = (
            has_model_permission(self.request.user, 'AttendanceRecord', 'view')
            or has_model_permission(self.request.user, 'Member', 'view')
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

        return context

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


class MemberCreateView(LoginRequiredMixin, CreateView):
    model = Member
    form_class = MemberForm
    template_name = 'members/member_form.html'
    success_url = reverse_lazy('members:member_list')
    login_url = '/accounts/login/'  # Redirect to custom login page

    def dispatch(self, request, *args, **kwargs):
        if not has_model_permission(request.user, 'Member', 'add'):
            raise PermissionDenied("You do not have permission to add members.")
        response = super().dispatch(request, *args, **kwargs)
        # Prevent form data from being cached in browser
        response['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        response['Pragma'] = 'no-cache'
        response['Expires'] = '0'
        return response

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['request'] = self.request
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['member_email_otp_enabled'] = member_email_otp_enabled()
        context['member_email_verified'] = False
        return context

    def form_invalid(self, form):
        print(f"DEBUG: Form is invalid, errors: {form.errors}")
        print(f"DEBUG: Form data: {form.data}")
        return super().form_invalid(form)

    def get_initial(self):
        initial = super().get_initial()
        # Pre-fill from lead if provided
        lead_id = self.request.GET.get('lead_id')
        if lead_id:
            try:
                from crm.models import Lead
                lead = Lead.objects.get(pk=lead_id)
                initial.update({
                    'name': f"{lead.first_name} {lead.last_name}".strip(),
                    'phone': lead.phone or '',
                    'email': lead.email or '',
                })
            except Lead.DoesNotExist:
                pass
        return initial

    def form_valid(self, form):
        print(f"DEBUG: Form is valid, selected_program: {form.cleaned_data.get('program_selection')}")
        # Auto-generate reg_no based on selected series
        selected_series = form.cleaned_data.get('reg_no_series', 'A')
        
        try:
            from django.db.models import F, Func, Value, IntegerField
            from django.db.models.functions import Substr, Length, Cast
            
            if selected_series == 'NUM':
                # Numeric series: 1, 2, 3, ...
                numeric_members = Member.objects.filter(reg_no__regex=r'^[0-9]+$')
                if numeric_members.exists():
                    highest_member = numeric_members.annotate(
                        num_value=Cast('reg_no', IntegerField())
                    ).order_by('-num_value').first()
                    next_num = int(highest_member.reg_no) + 1
                    next_reg_no = str(next_num)
                else:
                    next_reg_no = "1"
                    
            elif selected_series == 'UQ':
                # UQ series: UQ-1, UQ-2, UQ-3, ...
                uq_members = Member.objects.filter(reg_no__iregex=r'^UQ-?[0-9]+$')
                if uq_members.exists():
                    # Extract numeric part from UQ-123 or UQ123 format
                    highest_member = None
                    max_num = 0
                    for member in uq_members:
                        # Extract number after UQ- or UQ
                        num_str = member.reg_no.replace('UQ-', '').replace('UQ', '')
                        try:
                            num = int(num_str)
                            if num > max_num:
                                max_num = num
                                highest_member = member
                        except ValueError:
                            continue
                    if highest_member:
                        next_num = max_num + 1
                        next_reg_no = f"UQ-{next_num}"
                    else:
                        next_reg_no = "UQ-1"
                else:
                    next_reg_no = "UQ-1"
                    
            else:
                # Letter series: A, B, C, D, E (e.g., A1, B2, C3, ...)
                prefix = selected_series
                series_members = Member.objects.filter(reg_no__regex=rf'^{prefix}[0-9]+$')
                
                if series_members.exists():
                    # Extract the numeric part and find the highest
                    highest_member = series_members.annotate(
                        num_value=Cast(Substr('reg_no', 2, Length('reg_no')), IntegerField())
                    ).order_by('-num_value').first()
                    
                    numeric_part = int(highest_member.reg_no[1:]) + 1
                    next_reg_no = f"{prefix}{numeric_part}"
                else:
                    # First member in this series
                    next_reg_no = f"{prefix}1"
            
            # Make sure the generated number doesn't already exist
            while Member.objects.filter(reg_no__iexact=next_reg_no).exists():
                if selected_series == 'NUM':
                    next_num = int(next_reg_no) + 1
                    next_reg_no = str(next_num)
                elif selected_series == 'UQ':
                    # Extract current number and increment
                    current_num = int(next_reg_no.replace('UQ-', '').replace('UQ', ''))
                    next_reg_no = f"UQ-{current_num + 1}"
                else:
                    # Extract current number and increment
                    current_num = int(next_reg_no[1:])
                    next_reg_no = f"{selected_series}{current_num + 1}"
                    
        except Exception as e:
            # If any error occurs, generate a unique number with a timestamp
            from datetime import datetime
            import random
            timestamp = datetime.now().strftime("%m%d%H%M")
            
            if selected_series == 'NUM':
                next_reg_no = f"{timestamp}"
            elif selected_series == 'UQ':
                next_reg_no = f"UQ-{timestamp}"
            else:
                next_reg_no = f"{selected_series}{timestamp}"
            
            # Make sure it's unique
            while Member.objects.filter(reg_no__iexact=next_reg_no).exists():
                random_suffix = random.randint(1, 99)
                if selected_series == 'NUM':
                    next_reg_no = f"{timestamp}{random_suffix}"
                elif selected_series == 'UQ':
                    next_reg_no = f"UQ-{timestamp}{random_suffix}"
                else:
                    next_reg_no = f"{selected_series}{timestamp}{random_suffix}"
            
        # Set the new registration number
        member = form.save(commit=False)
        member.reg_no = next_reg_no
        _apply_member_email_verification(self.request, member)
        # Photo is never written by ModelForm — Cloudinary helper after pk exists
        member.save()
        _apply_member_photo_from_form(self.request, form, member)
        
        # Create the membership record using the new MemberMembership model
        # Get form data for membership
        selected_program = form.cleaned_data.get('program_selection', 'GP')
        plan = form.cleaned_data.get('membership_plan', 'Monthly')
        start_date = form.cleaned_data.get('membership_start_date')
        months_duration = form.cleaned_data.get('months_duration') if plan == 'Custom' else None
        
        # Calculate end date based on plan
        if start_date:
            if plan == '1 Day':
                end_date = start_date + timedelta(days=1)
            elif plan == 'Monthly':
                end_date = start_date + relativedelta(months=1)
            elif plan == 'Quarterly':
                end_date = start_date + relativedelta(months=3)
            elif plan == 'Annual':
                end_date = start_date + relativedelta(months=12)
            elif plan == 'Custom':
                months = months_duration or 1
                end_date = start_date + relativedelta(months=months)
            else:
                end_date = start_date + relativedelta(months=1)  # Default to monthly
            
            # Enforce centralized business rule: no overlap within same type; allow GP with PP
            from .models import MemberMembership as MM
            is_valid, error_message = MM.validate_membership_overlap(
                member=member,
                membership_type='Gym' if selected_program == 'GP' else 'Personal Programme',
                program_type=selected_program,
                start_date=start_date,
                end_date=end_date,
            )
            if not is_valid:
                messages.error(self.request, error_message)
                return super().form_invalid(form)

            if selected_program == 'GP':
                # Create the GP membership record
                MemberMembership.objects.create(
                    member=member,
                    membership_type='Gym',
                    program_type='GP',
                    plan=plan,
                    start_date=start_date,
                    end_date=end_date
                )
        # Create initial payment for selected program
        if selected_program == 'GP':
            amount = form.cleaned_data['amount']
            rem_amount = form.cleaned_data['rem_amount'] if form.cleaned_data['rem_amount'] not in [None, ''] else 0
            payment_method = form.cleaned_data.get('payment_method', 'CASH')
            transaction_id = form.cleaned_data.get('transaction_id', '')
            
            gp_period = member.memberships.filter(membership_type='Gym', start_date=start_date, end_date=end_date).first()
            PaymentHistory.objects.create(
                member=member,
                period=gp_period,
                payment_date=timezone.now().date(),
                amount=amount,
                rem_amount=rem_amount,
                payment_type='GYM',
                payment_method=payment_method,
                transaction_id=transaction_id,
                notes='Initial payment on member creation'
            )
        # If PP is chosen or add_pp is checked, create PP MemberMembership and PaymentHistory
        if selected_program == 'PP' or form.cleaned_data.get('add_pp'):
            pp_plan = form.cleaned_data.get('pp_plan')
            pp_start_date = form.cleaned_data.get('pp_start_date')
            pp_end_date = form.cleaned_data.get('pp_end_date')
            pp_months_duration = form.cleaned_data.get('pp_months_duration') if pp_plan == 'Custom' else None
            pp_amount = form.cleaned_data.get('pp_amount')
            pp_rem_amount = form.cleaned_data.get('pp_rem_amount') if form.cleaned_data.get('pp_rem_amount') not in [None, ''] else 0
            pp_payment_method = form.cleaned_data.get('pp_payment_method', 'CASH')
            pp_transaction_id = form.cleaned_data.get('pp_transaction_id', '')
            
            if pp_plan and pp_start_date:
                # Prefer submitted end date; recalculate Custom from months if needed
                if not pp_end_date:
                    if pp_plan == '1 Day':
                        pp_end_date = pp_start_date + timedelta(days=1)
                    elif pp_plan == 'Monthly':
                        pp_end_date = pp_start_date + relativedelta(months=1)
                    elif pp_plan == 'Quarterly':
                        pp_end_date = pp_start_date + relativedelta(months=3)
                    elif pp_plan == 'Annual':
                        pp_end_date = pp_start_date + relativedelta(months=12)
                    elif pp_plan == 'Custom':
                        pp_end_date = pp_start_date + relativedelta(months=pp_months_duration or 1)
                    else:
                        pp_end_date = pp_start_date + relativedelta(months=1)

            if pp_plan and pp_start_date and pp_end_date:
                # Enforce centralized rule: disallow overlap only with same PP type
                from .models import MemberMembership as MM
                is_valid, error_message = MM.validate_membership_overlap(
                    member=member,
                    membership_type='Personal Programme',
                    program_type='PP',
                    start_date=pp_start_date,
                    end_date=pp_end_date,
                )
                if not is_valid:
                    messages.error(self.request, error_message)
                    return super().form_invalid(form)
                
                # Create PP membership first
                pp_membership = MemberMembership.objects.create(
                    member=member,
                    membership_type='Personal Programme',
                    plan=pp_plan,
                    program_type='PP',
                    start_date=pp_start_date,
                    end_date=pp_end_date
                )
                
                # Create PP payment if amount is provided, using the PP start date
                if pp_amount not in [None, '']:
                    PaymentHistory.objects.create(
                        member=member,
                        period=pp_membership,
                        payment_date=pp_start_date,
                        amount=pp_amount,
                        rem_amount=pp_rem_amount,
                        payment_type='PP',
                        payment_method=pp_payment_method,
                        transaction_id=pp_transaction_id,
                        notes='Initial PP payment on member creation'
                    )
        # Handle lead conversion if this member was created from a lead
        lead_id = self.request.GET.get('lead_id')
        if lead_id:
            try:
                from crm.models import Lead, LeadConversion
                lead = Lead.objects.get(pk=lead_id)
                
                # Create conversion record
                LeadConversion.objects.create(
                    lead=lead,
                    converted_to_member=member,
                    conversion_value=0,  # Default value, can be updated later
                    conversion_date=timezone.now().date(),
                    notes=f'Converted to member {member.name} (Reg: {member.reg_no})',
                    created_by=self.request.user
                )
                
                # Update lead status
                lead.converted_to_member = member
                lead.converted_at = timezone.now()
                lead.save()
                
                # Add conversion success message
                messages.success(self.request, f'Lead converted to member {member.name} (Reg: {member.reg_no}) successfully!')
                
            except Exception as e:
                # If lead conversion fails, still show member creation success
                messages.warning(self.request, f'Member created successfully, but lead conversion failed: {str(e)}')

        # Log the member creation
        log_audit(
            model_name='Member',
            object_id=member.pk,
            action='CREATE',
            after_data={
                'name': member.name,
                'phone': member.phone,
                'email': member.email,
                'gender': member.gender,
                'aadhaar_number': member.aadhaar_number,
                'reg_no': member.reg_no,
                'referred_by_id': member.referred_by_id,
                'referred_by_reg_no': member.referred_by.reg_no if member.referred_by_id else None,
            },
            user=self.request.user,
            request=self.request,
            reason=f"New member created via form"
        )
        
        # Log activity
        log_activity(
            user=self.request.user,
            action='Member Added',
            description=f'Added new member: {member.name} (Registration: {member.reg_no}, Contact: {member.phone or "Not provided"}, Email: {member.email or "Not provided"}, Gender: {member.get_gender_display() if member.gender else "Not provided"}, Aadhaar: {member.aadhaar_number or "Not provided"})',
            request=self.request
        )

        # Referral reward: +1 month on referrer's active GP/PP (only if new plan >= 12 months)
        referrer = form.cleaned_data.get('referred_by') or member.referred_by
        if referrer:
            from .referral_utils import apply_referral_reward
            from .models import MemberReferralReward
            reward = apply_referral_reward(
                referred_member=member,
                referrer=referrer,
                user=self.request.user,
                request=self.request,
            )
            if reward and reward.status == MemberReferralReward.STATUS_APPLIED:
                parts = []
                for ext in reward.extensions or []:
                    parts.append(
                        f"{ext.get('program_type')}: {ext.get('old_end')} → {ext.get('new_end')}"
                    )
                detail = '; '.join(parts) if parts else 'active membership(s)'
                messages.success(
                    self.request,
                    f"Referral bonus: extended {referrer.name} ({referrer.reg_no}) by 1 month ({detail}).",
                )
            elif reward and reward.status == MemberReferralReward.STATUS_SKIPPED:
                messages.warning(
                    self.request,
                    f"Member saved, but referral bonus was not applied: "
                    f"{referrer.name} ({referrer.reg_no}) has no active GP/PP membership.",
                )
            elif reward and reward.status == MemberReferralReward.STATUS_SKIPPED_SHORT:
                messages.warning(
                    self.request,
                    f"Member saved, but referral bonus was not applied: "
                    f"bonus requires the new member's membership to be at least 12 months (1 year).",
                )

        # Add success message
        messages.success(self.request, f"Member {member.name} created successfully with registration number {member.reg_no}")
        
        self.object = member
        # Offer WhatsApp invoice on next screen when phone + payment exist
        payment = (
            PaymentHistory.objects.filter(member=member, refers_to__isnull=True)
            .order_by('-pk')
            .first()
        )
        if payment and member.phone:
            self.request.session['offer_invoice_whatsapp'] = True
            return HttpResponseRedirect(
                reverse('members:generate_invoice', args=[member.pk, payment.pk])
            )
        return HttpResponseRedirect(self.get_success_url())

    def get_success_url(self):
        # Always redirect to member detail page to prevent back button issues
        return reverse('members:member_detail', args=[self.object.pk])

class MemberUpdateView(LoginRequiredMixin, UpdateView):
    model = Member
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
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['request'] = self.request
        # For edit profile, we don't need membership-related kwargs
        # The form will handle personal information only
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['member_email_otp_enabled'] = member_email_otp_enabled()
        context['member_email_verified'] = bool(
            self.object and self.object.email and self.object.email_verified
        )
        return context

    def form_valid(self, form):
        # When updating a member, we keep the existing registration number
        member = form.save(commit=False)
        
        # Registration numbers cannot be changed once assigned
        
        # Note: When editing, only personal information is updated
        # Membership data is handled through the separate edit_membership view
        
        # For edit mode, capture changes before saving
        if self.object:  # This is an edit, not a new member
            old_name = self.object.name
            old_phone = self.object.phone
            old_email = self.object.email
            old_dob = self.object.dob
            old_aadhaar = self.object.aadhaar_number
            old_gender = self.object.gender

            _apply_member_email_verification(
                self.request, member, previous_email=old_email
            )
            
            # Save personal fields only — never persist photo via ModelForm
            member.save()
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
            
            change_summary = ", ".join(changes) if changes else "Profile information updated"
            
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
        
        # For new members, process payment information if provided
        amount = form.cleaned_data.get('amount')
        rem_amount = form.cleaned_data.get('rem_amount', 0) or 0
        
        # Check if this is an update to existing payment or a new payment
        if amount is not None:
            today = timezone.now().date()
            
            # Look for existing Gym payment from today
            payment = PaymentHistory.objects.filter(
                member=member,
                payment_type='GYM',
                payment_date=today
            ).first()
            
            # If no payment from today exists, look for the latest payment to update
            if not payment:
                latest_payment = PaymentHistory.objects.filter(
                    member=member,
                    payment_type='GYM'
                ).order_by('-payment_date').first()
                
                # If latest payment exists and is recent (within 7 days), update it instead of creating new
                if latest_payment and (today - latest_payment.payment_date).days <= 7:
                    payment = latest_payment
            
            if payment:
                # Update existing payment
                old_amount = payment.amount
                old_rem_amount = payment.rem_amount
                
                payment.amount = amount
                payment.rem_amount = rem_amount
                
                # Add note about the update
                update_note = f'Updated during member edit. Previous: Amount={old_amount}, Rem Amount={old_rem_amount}'
                if payment.notes:
                    payment.notes += f' | {update_note}'
                else:
                    payment.notes = update_note
                    
                payment.save()
                
                # Add message about updated payment
                messages.success(self.request, f"Updated existing payment from {payment.payment_date}: ₹{old_amount} → ₹{amount}")
            else:
                # Create new payment
                new_payment = PaymentHistory.objects.create(
                    member=member,
                    payment_date=timezone.now().date(),
                    amount=amount,
                    rem_amount=rem_amount,
                    payment_type='GYM',
                    notes='Payment added during member edit'
                )
                
                # Add message about new payment
                messages.success(self.request, f"Added new payment: ₹{amount} on {new_payment.payment_date}")
        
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
                        notes='PP payment on creation'
                    )
                messages.success(self.request, f"Personal Programme membership added for {member.name}!")
                
        # Add general success message if not already added
        if not messages.get_messages(self.request):
            messages.success(self.request, f"Member {member.name}'s details updated successfully!")
                    
        return super().form_valid(form)

class MemberDeleteView(LoginRequiredMixin, DeleteView):
    model = Member
    template_name = 'members/member_confirm_delete.html'
    context_object_name = 'member'
    success_url = reverse_lazy('members:member_list')
    login_url = '/admin/login/'  # Redirect to admin login page

    def dispatch(self, request, *args, **kwargs):
        if not has_model_permission(request.user, 'Member', 'delete'):
            raise PermissionDenied("You do not have permission to delete members.")
        return super().dispatch(request, *args, **kwargs)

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


def _today_punch_feed(today):
    """Live biometric feed — not cached so check-ins show immediately."""
    from .models import PunchLog
    from members.utils.punch_ingest import verify_label

    today_start = timezone.make_aware(datetime.combine(today, datetime.min.time()))
    today_punches = list(
        PunchLog.objects.filter(punched_at__gte=today_start)
        .select_related('member')
        .order_by('-punched_at')[:40]
    )
    for punch in today_punches:
        punch.verify_label = verify_label(punch.verify_type)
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


# Dashboard View
@login_required
def dashboard(request):
    from django.core.cache import cache

    today = timezone.now().date()
    cache_key = f'dashboard_metrics:{today.isoformat()}'
    metrics = cache.get(cache_key)
    if metrics is None:
        metrics = _build_dashboard_metrics(today)
        cache.set(cache_key, metrics, 90)

    context = {
        **metrics,
        **_today_punch_feed(today),
        'is_admin': request.user.is_superuser,
        'is_staff': request.user.is_staff and not request.user.is_superuser,
    }
    return render(request, 'members/dashboard.html', context)

# New View for Single Reminder
@login_required
def send_single_reminder(request, pk):
    from members.utils.mail import send_client_email_message, client_from_email, client_email_ready

    if not (
        has_model_permission(request.user, 'Member', 'change')
        or has_model_permission(request.user, 'Member', 'view')
    ):
        raise PermissionDenied("You do not have permission to send member reminders.")

    member = get_object_or_404(Member, pk=pk)
    recipient_email = (member.email or '').strip()
    admin_email = getattr(settings, 'ADMIN_EMAIL', None)
    admin_emails = get_admin_emails()

    if not recipient_email or '@' not in recipient_email:
        messages.error(request, f"Cannot send reminder: Member '{member.name}' has invalid contact info ('{recipient_email}').")
        return redirect('members:member_list')

    if not client_email_ready():
        messages.error(
            request,
            "Cannot send reminder: client email is not configured. "
            "On web set RESEND_API_KEY; on desk set CLIENT_EMAIL_* in .env."
        )
        referer_url = request.META.get('HTTP_REFERER', reverse_lazy('members:member_list'))
        return redirect(referer_url)

    context = {'member': member, 'gym': {'name': gym_name()}}
    try:
        # --- Part 1: Email to Member (client SMTP) ---
        email_content = render_to_string('emails/expiry_reminder.txt', context).strip()
        subject_line, email_body = email_content.split('\n', 1)

        send_client_email_message(
            subject=subject_line.replace('Subject: ', '').strip(),
            body=email_body.strip(),
            to=[recipient_email],
        )
        messages.success(request, f"Member reminder sent successfully to {member.name} ({recipient_email}) via gym email.")

        # --- Part 2: Email to Admins (system SMTP) ---
        if admin_emails:
            admin_subject = f"Manual Reminder Sent: {member.name}"
            latest_gp = member.memberships.filter(membership_type='Gym').order_by('-end_date').first()
            latest_end = latest_gp.end_date if latest_gp else None
            admin_message = f"An expiry reminder was manually sent to {member.name} ({recipient_email}) by user {request.user.username}. Member expires on: {latest_end}."
            try:
                send_system_mail(
                    subject=admin_subject,
                    message=admin_message,
                    recipient_list=admin_emails,
                    fail_silently=False,
                )
                messages.info(request, f"Admin notification sent successfully to {len(admin_emails)} admin(s).")
            except Exception:
                 messages.error(
                     request,
                     'Reminder sent to the member, but the admin copy could not be delivered. Please try again later.',
                 )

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

    member = get_object_or_404(Member, pk=pk)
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
        membership = get_object_or_404(MemberMembership, pk=membership_pk, member=member)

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

    member = get_object_or_404(Member, pk=pk)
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
    if not has_model_permission(request.user, 'Member', 'export'):
        raise PermissionDenied("You do not have permission to trigger Excel backups.")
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

@login_required
def edit_payment(request, pk, payment_pk):
    if not has_model_permission(request.user, 'PaymentHistory', 'change'):
        raise PermissionDenied("You do not have permission to edit payments.")
    payment = get_object_or_404(PaymentHistory, pk=payment_pk, member_id=pk)
    
    if request.method == 'POST':
        form = PaymentHistoryForm(request.POST, instance=payment, member=payment.member, is_adding=False)
        if form.is_valid():
            try:
                # Capture before data for activity log
                before_amount = payment.amount
                before_date = payment.payment_date
                before_method = payment.payment_method
                before_type = payment.payment_type
                
                # Don't merge refunds with original payments - they should remain separate
                if payment.refers_to:
                    # For refunds, just save normally without merging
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
                    # For regular payments, check if there's another payment on the same date (excluding current payment)
                    existing_payment = PaymentHistory.objects.filter(
                        member_id=pk,
                        payment_date=form.cleaned_data['payment_date']
                    ).exclude(pk=payment_pk).first()
                    
                    if existing_payment and not existing_payment.refers_to:
                        # Only merge if the existing payment is also a regular payment (not a refund)
                        # Update the notes of the existing payment
                        existing_payment.notes = form.cleaned_data['notes']
                        existing_payment.save()
                        # Delete the current payment since we've merged it with the existing one
                        payment.delete()
                        log_activity(
                            user=request.user,
                            action='Payment Updated',
                            description=f'Updated and merged payment of ₹{before_amount} for {payment.member.name} with existing payment on {form.cleaned_data["payment_date"].strftime("%d-%m-%Y")}',
                            request=request
                        )
                        messages.success(request, "Payment record updated and merged with existing payment for the same date.")
                    else:
                        # No other regular payment on this date, save as normal
                        form.save()
                        payment.refresh_from_db()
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
                return redirect('members:member_detail', pk=pk)
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(request, client_safe_error(e, action='update this payment'))
    else:
        form = PaymentHistoryForm(instance=payment, member=payment.member, is_adding=False)
    
    return render(request, 'members/payment_form.html', {
        'form': form,
        'member': payment.member,
        'payment': payment
    })

@login_required
def collect_member_dues(request, pk):
    """Record balance payment(s) and clear rem_amount on pending payment rows."""
    if request.method != 'POST':
        return redirect('members:incomplete_info_members')
    if not has_model_permission(request.user, 'PaymentHistory', 'add'):
        raise PermissionDenied("You do not have permission to record payments.")

    member = get_object_or_404(Member, pk=pk)
    pending = list(
        PaymentHistory.objects.filter(
            member=member,
            rem_amount__gt=0,
            refers_to__isnull=True,
        ).select_related('period').order_by('payment_date', 'pk')
    )
    if not pending:
        messages.info(request, f"No pending dues for {member.name}.")
        return redirect('members:incomplete_info_members')

    today = timezone.now().date()
    total_collected = Decimal('0')
    created_count = 0

    from django.db import transaction

    try:
        with transaction.atomic():
            for original in pending:
                balance = original.rem_amount
                if balance is None or balance <= 0:
                    continue
                balance_payment = PaymentHistory(
                    member=member,
                    period=original.period,
                    payment_date=today,
                    amount=balance,
                    rem_amount=0,
                    payment_type=original.payment_type,
                    payment_method=original.payment_method or 'CASH',
                    notes=f"Balance payment — cleared dues from payment dated {original.payment_date:%d-%m-%Y}",
                )
                balance_payment.full_clean()
                balance_payment.save()
                original.rem_amount = 0
                original.save(update_fields=['rem_amount'])
                total_collected += balance
                created_count += 1

                log_audit(
                    model_name='PaymentHistory',
                    object_id=balance_payment.pk,
                    action='CREATE',
                    after_data={
                        'member_id': member.pk,
                        'amount': str(balance_payment.amount),
                        'rem_amount': '0',
                        'payment_date': balance_payment.payment_date.isoformat(),
                        'payment_type': balance_payment.payment_type,
                        'cleared_from_payment_id': original.pk,
                    },
                    user=request.user,
                    request=request,
                    reason="Dues collected from member list",
                )

        log_activity(
            user=request.user,
            action='Dues Collected',
            description=(
                f"Collected ₹{total_collected} pending balance for {member.name} "
                f"({created_count} payment{'s' if created_count != 1 else ''})"
            ),
            request=request,
        )
        messages.success(
            request,
            f"Collected ₹{total_collected:,.2f} from {member.name}. Pending balance cleared.",
        )
    except Exception as exc:
        from members.utils.client_messages import client_safe_error
        messages.error(request, client_safe_error(exc, action='collect dues'))

    return redirect('members:incomplete_info_members')


@login_required
def add_payment(request, pk):
    if not has_model_permission(request.user, 'PaymentHistory', 'add'):
        raise PermissionDenied("You do not have permission to add payments.")
    member = get_object_or_404(Member, pk=pk)
    
    if request.method == 'POST':
        form = PaymentHistoryForm(request.POST, member=member, is_adding=True)
        if form.is_valid():
            try:
                # Create new payment
                payment = form.save(commit=False)
                payment.member = member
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
                
                payment.save()
                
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
                return redirect('members:member_detail', pk=pk)
            except ValidationError:
                # Validation errors are already added to form, just pass
                pass
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(request, client_safe_error(e, action='add this payment'))
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = PaymentHistoryForm(member=member, is_adding=True)
    
    return render(request, 'members/payment_form.html', {
        'form': form,
        'member': member
    })

@login_required
def delete_payment(request, pk, payment_pk):
    """Delete a payment and all linked refunds."""
    if not has_model_permission(request.user, 'PaymentHistory', 'delete'):
        raise PermissionDenied("You do not have permission to delete payments.")
    
    member = get_object_or_404(Member, pk=pk)
    payment = get_object_or_404(PaymentHistory, pk=payment_pk, member=member)
    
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
        log_activity(
            user=request.user,
            action='Payment Deleted',
            description=f'Deleted payment of {payment_details} for {member.name} ({payment.get_payment_type_display()}){refund_info}',
            request=request
        )
        
        # Delete the payment itself
        payment.delete()
        
        if refund_count > 0:
            messages.success(request, f"Payment and {refund_count} linked refund(s) deleted successfully.")
        else:
            messages.success(request, "Payment deleted successfully.")
        return redirect('members:member_detail', pk=pk)
    
    # For GET request, show confirmation page with related information
    linked_refunds = PaymentHistory.objects.filter(refers_to=payment)
    return render(request, 'members/payment_confirm_delete.html', {
        'member': member,
        'payment': payment,
        'linked_refunds': linked_refunds,
        'refund_count': linked_refunds.count(),
    })

@login_required
def add_refund(request, pk, payment_pk):
    if not has_model_permission(request.user, 'PaymentHistory', 'refund'):
        raise PermissionDenied("You do not have permission to refund payments.")
    original = get_object_or_404(PaymentHistory, pk=payment_pk, member_id=pk)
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
            )
            try:
                refund.full_clean()
                refund.save()
                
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
                return redirect('members:member_detail', pk=pk)
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(request, client_safe_error(e, action='record this refund'))
    else:
        form = PaymentRefundForm()

    return render(request, 'members/payment_refund_form.html', {
        'form': form,
        'member': original.member,
        'payment': original,
    })

def _renewal_package_meta_json():
    import json
    from members.models import MembershipPackage

    return json.dumps(
        {
            str(p.pk): {
                'duration_value': p.duration_value,
                'duration_unit': p.duration_unit,
                'base_rate': str(p.base_rate),
                'program_type': p.program_type,
                'legacy_plan': p.legacy_plan_label(),
            }
            for p in MembershipPackage.objects.filter(is_active=True)
        }
    )


@login_required
def renew_member(request, pk):
    if not has_model_permission(request.user, 'Member', 'renew'):
        raise PermissionDenied("You do not have permission to renew members.")
    # Ensure the `request` object is passed correctly to the `renew_member` function
    if not request:
        raise ValueError("The `request` object is missing. Ensure it is passed correctly.")
        
    member = get_object_or_404(Member, pk=pk)
    package_meta_json = _renewal_package_meta_json()
    today = timezone.now().date()
    # Check if member has any previous PP membership
    pp_membership = member.memberships.filter(membership_type='Personal Programme').first()
    has_pp = bool(pp_membership)
    pp_payment = None
    if pp_membership:
        pp_payment = member.payments.filter(payment_type='PP', payment_date=pp_membership.start_date).first()
    if request.method == 'POST':
        form = RenewalForm(request.POST)
        if form.is_valid():
            try:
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

                from members.utils.member_create import next_invoice_number

                def _tax_for(pkg, amt):
                    if not pkg:
                        return None, None
                    return pkg.tax_split(amt)

                # Check if renew_gp is in the form data
                renew_gp_value = form.cleaned_data.get('renew_gp', True)  # Default to True if not in form
                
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
                        messages.error(request, error_message)
                        return render(request, 'members/renewal_form.html', {
                            'form': form, 
                            'member': member, 
                            'has_pp': has_pp,
                            'membership_status': get_membership_status_data(member),
                            'package_meta_json': _renewal_package_meta_json(),
                        })

                    # Create a new Gym membership period instead of a separate renewal record
                    new_gp_period = MemberMembership.objects.create(
                        member=member,
                        package=package,
                        membership_type='Gym',
                        plan=(f"{months_duration} Months" if plan == 'Custom' and months_duration else plan),
                        program_type='GP',
                        start_date=renewal_start_date,
                        end_date=renewal_end_date,
                        add_on_days=add_on_days,
                        status=MemberMembership.STATUS_ACTIVE,
                    )

                    cgst, sgst = _tax_for(package, amount)
                    # Create payment record for GP renewal using renewal start date
                    invoice_payment = PaymentHistory.objects.create(
                        member=member,
                        period=new_gp_period,
                        payment_date=renewal_start_date,
                        amount=amount,
                        rem_amount=rem_amount,
                        payment_type='GYM',
                        payment_method=payment_method,
                        transaction_id=transaction_id,
                        invoice_number=next_invoice_number(),
                        cgst_amount=cgst,
                        sgst_amount=sgst,
                        notes=notes
                    )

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
                                messages.error(request, error_message)
                                return render(request, 'members/renewal_form.html', {
                            'form': form, 
                            'member': member, 
                            'has_pp': has_pp,
                            'membership_status': get_membership_status_data(member),
                            'package_meta_json': _renewal_package_meta_json(),
                        })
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
                            # Create or update payment for PP using PP start date
                            pp_payment = member.payments.filter(payment_type='PP', payment_date=pp_start_date).first()
                        if pp_amount not in [None, '']:
                            cgst, sgst = _tax_for(pp_package, pp_amount)
                            if pp_payment:
                                pp_payment.amount = pp_amount
                                pp_payment.rem_amount = pp_rem_amount
                                pp_payment.payment_date = pp_start_date
                                pp_payment.payment_method = pp_payment_method
                                pp_payment.transaction_id = pp_transaction_id
                                pp_payment.notes = pp_notes
                                if not pp_payment.invoice_number:
                                    pp_payment.invoice_number = next_invoice_number()
                                pp_payment.cgst_amount = cgst
                                pp_payment.sgst_amount = sgst
                                pp_payment.save()
                            else:
                                # Use module-level PaymentHistory import
                                invoice_payment = PaymentHistory.objects.create(
                                    member=member,
                                    period=new_pp_period,
                                    payment_date=pp_start_date,
                                    amount=pp_amount,
                                    rem_amount=pp_rem_amount,
                                    payment_type='PP',
                                    payment_method=pp_payment_method,
                                    transaction_id=pp_transaction_id,
                                    invoice_number=next_invoice_number(),
                                    cgst_amount=cgst,
                                    sgst_amount=sgst,
                                    notes=pp_notes
                                )
                            if invoice_payment is None and pp_payment:
                                invoice_payment = pp_payment
                            messages.success(request, f"Personal Programme membership renewed successfully for {member.name}!")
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
                        pp_notes = form.cleaned_data.get('pp_notes', 'PP payment on renewal')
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
                                messages.error(request, error_message)
                                return render(request, 'members/renewal_form.html', {
                            'form': form, 
                            'member': member, 
                            'has_pp': has_pp,
                            'membership_status': get_membership_status_data(member),
                            'package_meta_json': _renewal_package_meta_json(),
                        })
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
                                cgst, sgst = _tax_for(pp_package, pp_amount)
                                invoice_payment = PaymentHistory.objects.create(
                                    member=member,
                                    period=new_pp_period,
                                    payment_date=pp_start_date,
                                    amount=pp_amount,
                                    rem_amount=pp_rem_amount,
                                    payment_type='PP',
                                    payment_method=pp_payment_method,
                                    transaction_id=pp_transaction_id,
                                    invoice_number=next_invoice_number(),
                                    cgst_amount=cgst,
                                    sgst_amount=sgst,
                                    notes=pp_notes
                                )
                
                messages.success(request, f"Membership renewed successfully for {member.name}")
                if invoice_payment and member.phone:
                    request.session['offer_invoice_whatsapp'] = True
                    return redirect(
                        'members:generate_invoice',
                        pk=pk,
                        payment_pk=invoice_payment.pk,
                    )
                return redirect('members:member_detail', pk=pk)
            except Exception as e:
                from members.utils.client_messages import client_safe_error
                messages.error(
                    request,
                    client_safe_error(e, action='renew this membership'),
                )
        else:
            # Form is invalid — always client-friendly wording (never JSON dumps).
            if form.errors:
                from members.utils.client_messages import flash_form_errors
                flash_form_errors(request, form)

            membership_status = get_membership_status_data(member)
            return render(request, 'members/renewal_form.html', {
                'form': form,
                'member': member,
                'has_pp': has_pp,
                'membership_status': membership_status,
                'package_meta_json': package_meta_json,
            })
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
            'amount': initial_package.base_rate if initial_package else None,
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
                initial['pp_amount'] = pp_pkg.base_rate
        form = RenewalForm(initial=initial)
    # Use centralized membership status utility for consistent data
    membership_status = get_membership_status_data(member)
    
    return render(request, 'members/renewal_form.html', {
        'form': form,
        'member': member,
        'has_pp': has_pp,
        'membership_status': membership_status,
        'package_meta_json': package_meta_json,
    })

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
                f"Your {plan} at {gym_name()} expired {days_expired} days ago on {membership_end_date.strftime('%d %b %Y')}.\n\n"
                f"We miss you at the gym! Please visit us soon to renew your membership and continue your fitness journey.\n\n"
                f"Contact us for special renewal offers.\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Thank you,\n{gym_name()}"
            )
        elif (membership_end_date - today).days <= 7:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"This is a friendly reminder that your {plan} at {gym_name()} expires in {days_left} days on {membership_end_date.strftime('%d %b %Y')}.\n\n"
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
                f"Your current {plan} expires on {membership_end_date.strftime('%d %b %Y')} ({days_left} days remaining).\n\n"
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
                f"Your {plan} at {gym_name()} expired {days_expired} days ago on {membership_end_date.strftime('%d %b %Y')}.\n\n"
                f"We miss you at the gym! Please visit us soon to renew your membership and continue your fitness journey.\n\n"
                f"Contact us for special renewal offers.\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Thank you,\n{gym_name()}"
            )
        elif (membership_end_date - today).days <= 7:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"This is a friendly reminder that your {plan} at {gym_name()} expires in {days_left} days on {membership_end_date.strftime('%d %b %Y')}.\n\n"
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
                f"Your current {plan} expires on {membership_end_date.strftime('%d %b %Y')} ({days_left} days remaining).\n\n"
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
    if not has_model_permission(request.user, 'Member', 'export'):
        raise PermissionDenied("You do not have permission to export member data.")
    # Generate OTP and send to the specific notification email accounts
    EXCEL_OTP_EMAILS = excel_otp_emails() or get_admin_emails()
    otp = random.randint(100000, 999999)
    request.session['excel_otp'] = str(otp)
    request.session['excel_otp_time'] = timezone.now().isoformat()
    try:
        send_system_mail(
            subject='Your OTP for Excel Download',
            message=f'Your OTP for downloading member data is: {otp}',
            recipient_list=EXCEL_OTP_EMAILS,
            fail_silently=False,
        )
        messages.info(request, f'An OTP has been sent to the configured email addresses.')
    except Exception as e:
        messages.error(request, 'Could not send the OTP. Please try again in a moment.')
        return redirect('members:member_list') # Or dashboard
    return render(request, 'members/excel_otp_form.html')

@login_required(login_url='/admin/login/')
def verify_otp_and_download_excel(request):
    if not has_model_permission(request.user, 'Member', 'export'):
        raise PermissionDenied("You do not have permission to export member data.")
    if request.method == 'POST':
        entered_otp = request.POST.get('otp')
        session_otp = request.session.get('excel_otp')
        otp_time_str = request.session.get('excel_otp_time')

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
            messages.error(request, 'OTP expired. Please request a new OTP.')
            if 'excel_otp' in request.session: del request.session['excel_otp']
            if 'excel_otp_time' in request.session: del request.session['excel_otp_time']
            return redirect('members:download_excel')

        if entered_otp != session_otp:
            messages.error(request, 'Invalid OTP. Please try again.')
            return render(request, 'members/excel_otp_form.html') # Re-render OTP form with error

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
    if not has_model_permission(request.user, 'Member', 'export'):
        raise PermissionDenied("You do not have permission to export member data.")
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
    
    member = get_object_or_404(Member, pk=pk)
    membership = get_object_or_404(MemberMembership, pk=membership_pk, member=member)
    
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
            
            # Handle payment update if provided — always prefer the period-linked payment
            # so editing dates does not create duplicate payments.
            amount = form.cleaned_data.get('amount')
            rem_amount = form.cleaned_data.get('rem_amount', 0) or 0
            payment_method = form.cleaned_data.get('payment_method')
            transaction_id = form.cleaned_data.get('transaction_id')
            
            if amount is not None:
                payment_type = 'GYM' if membership.program_type == 'GP' else 'PP'
                payment = (
                    PaymentHistory.objects
                    .filter(period=membership, refers_to__isnull=True)
                    .order_by('payment_date', 'id')
                    .first()
                )
                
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
                        notes=f'Payment for {membership.membership_type} membership ({membership.plan})'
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
    
    return render(request, 'members/edit_membership.html', {
        'form': form,
        'member': member,
        'membership': membership,
    })

# ===== MEMBERSHIP MANAGEMENT VIEWS =====

@login_required
def convert_membership(request, pk, membership_pk):
    """Convert a membership between GP and PP."""
    if not has_model_permission(request.user, 'MemberMembership', 'convert'):
        raise PermissionDenied("You do not have permission to convert memberships.")
    
    member = get_object_or_404(Member, pk=pk)
    membership = get_object_or_404(MemberMembership, pk=membership_pk, member=member)
    
    if request.method == 'POST':
        # Capture data before conversion
        before_data = {
            'membership_type': membership.membership_type,
            'program_type': membership.program_type,
        }
        
        # Get all payments linked to this membership
        linked_payments = PaymentHistory.objects.filter(period=membership)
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
        
        # Update all linked payments to match the new membership type
        if payment_count > 0:
            # Update payment types
            linked_payments.update(payment_type=new_payment_type)
            
            # Also update all refunds linked to these payments
            for payment in linked_payments:
                refunds = PaymentHistory.objects.filter(refers_to=payment)
                if refunds.exists():
                    refunds.update(payment_type=new_payment_type)
        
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
    """Transfer a membership from one member to another."""
    if not has_model_permission(request.user, 'MemberMembership', 'change'):
        raise PermissionDenied("You do not have permission to transfer memberships.")
    
    member = get_object_or_404(Member, pk=pk)
    membership = get_object_or_404(MemberMembership, pk=membership_pk, member=member)
    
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
            
            # Create new membership for target member
            new_membership = MemberMembership.objects.create(
                member=target_member,
                membership_type=membership.membership_type,
                plan=membership.plan,
                program_type=membership.program_type,
                start_date=start_date,
                end_date=end_date,
                notes=f"Transferred from {member.name} (Reg No: {member.reg_no})",
                transferred_from=member,
                transferred_at=timezone.now(),
                transferred_by=request.user
            )
            
            # Transfer linked payments to the new membership
            linked_payments = PaymentHistory.objects.filter(period=membership)
            payment_count = linked_payments.count()
            
            if payment_count > 0:
                # Update payments to link to new membership
                linked_payments.update(period=new_membership, member=target_member)
                
                # Also update all refunds linked to these payments
                for payment in linked_payments:
                    refunds = PaymentHistory.objects.filter(refers_to=payment)
                    if refunds.exists():
                        refunds.update(member=target_member)
            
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
            payment_info = f" ({payment_count} payment(s) transferred)" if payment_count > 0 else ""
            log_activity(
                user=request.user,
                action='Membership Transferred',
                description=f'Transferred {membership_details} from {member.name} (Reg No: {member.reg_no}) to {target_member.name} (Reg No: {target_member.reg_no}) for period {start_date} to {end_date}{payment_info}',
                request=request
            )
            
            if payment_count > 0:
                messages.success(request, f"Membership transferred successfully. {payment_count} linked payment(s) transferred to {target_member.name}.")
            else:
                messages.success(request, f"Membership transferred successfully to {target_member.name}.")
            return redirect('members:member_detail', pk=pk)
    else:
        form = TransferMembershipForm(source_member=member, source_membership=membership)
    
    return render(request, 'members/membership_transfer_form.html', {
        'member': member,
        'membership': membership,
        'form': form,
    })

@login_required
def delete_membership(request, pk, membership_pk):
    """Delete a specific membership and all related information."""
    if not has_model_permission(request.user, 'MemberMembership', 'delete'):
        raise PermissionDenied("You do not have permission to delete memberships.")
    
    member = get_object_or_404(Member, pk=pk)
    membership = get_object_or_404(MemberMembership, pk=membership_pk, member=member)
    
    if request.method == 'POST':
        # Get all related payment records linked to this membership
        related_payments = PaymentHistory.objects.filter(period=membership)
        payment_count = related_payments.count()
        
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
        
        # Delete all related payment records (this will cascade delete PaymentAuditLog records)
        if payment_count > 0:
            related_payments.delete()
        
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
        
        if payment_count > 0:
            messages.success(request, f"Membership and {payment_count} related payment(s) deleted successfully for {member.name}.")
        else:
            messages.success(request, f"Membership deleted successfully for {member.name}.")
        
        return redirect('members:member_detail', pk=pk)
    
    # For GET request, show confirmation page with related information
    related_payments = PaymentHistory.objects.filter(period=membership)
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

@login_required
def role_management(request):
    """Role management interface."""
    if not has_model_permission(request.user, 'Role', 'manage'):
        raise PermissionDenied("You do not have permission to manage roles.")
    
    roles = Role.objects.all().order_by('name')
    
    if request.method == 'POST':
        # Handle role creation/update
        role_name = request.POST.get('name')
        role_description = request.POST.get('description')
        selected_permissions = request.POST.getlist('permissions')
        
        try:
            # Convert checkbox permissions to structured format
            permissions = {
                'Member': {
                    'view': 'member_view' in selected_permissions,
                    'add': 'member_add' in selected_permissions,
                    'change': 'member_change' in selected_permissions,
                    'delete': 'member_delete' in selected_permissions,
                    'export': 'member_export' in selected_permissions,
                    'renew': 'member_renew' in selected_permissions,
                    'edit_profile': 'member_edit_profile' in selected_permissions,
                    'bulk_email': 'member_bulk_email' in selected_permissions,
                },
                'PaymentHistory': {
                    'view': 'payment_view' in selected_permissions,
                    'add': 'payment_add' in selected_permissions,
                    'change': 'payment_change' in selected_permissions,
                    'delete': 'payment_delete' in selected_permissions,
                    'export': 'payment_export' in selected_permissions,
                    'refund': 'payment_refund' in selected_permissions,
                    'invoice': 'payment_invoice' in selected_permissions,
                },
                'MemberMembership': {
                    'view': 'membership_view' in selected_permissions,
                    'add': 'membership_add' in selected_permissions,
                    'change': 'membership_change' in selected_permissions,
                    'delete': 'membership_delete' in selected_permissions,
                    'export': 'membership_export' in selected_permissions,
                    'convert': 'membership_convert' in selected_permissions,
                },
                'MemberPlan': {
                    'view': 'plan_view' in selected_permissions,
                    'generate': 'plan_generate' in selected_permissions,
                    'add': 'plan_generate' in selected_permissions,
                    'email': 'plan_email' in selected_permissions,
                    'export': 'plan_export' in selected_permissions,
                },
                'AttendanceRecord': {
                    'view': 'attendance_view' in selected_permissions,
                    'mark': 'attendance_mark' in selected_permissions,
                    'change': 'attendance_mark' in selected_permissions,
                    'export': 'attendance_export' in selected_permissions,
                },
                'AuditLog': {
                    'view': 'audit_view' in selected_permissions,
                    'export': 'audit_export' in selected_permissions,
                },
                'ActivityLog': {
                    'view': 'audit_view' in selected_permissions,
                },
                'Role': {
                    'manage': 'role_manage' in selected_permissions,
                },
                'UserRole': {
                    'manage': 'user_manage' in selected_permissions,
                },
                'Lead': {
                    'view': 'lead_view' in selected_permissions,
                    'add': 'lead_add' in selected_permissions,
                    'change': 'lead_change' in selected_permissions,
                    'delete': 'lead_delete' in selected_permissions,
                    'export': 'lead_export' in selected_permissions,
                    'manage': 'lead_manage' in selected_permissions,
                },
                'Employee': {
                    'view': 'employee_view' in selected_permissions,
                    'add': 'employee_add' in selected_permissions,
                    'change': 'employee_change' in selected_permissions,
                    'delete': 'employee_delete' in selected_permissions,
                },
                'StaffShift': {
                    'view': 'staff_shift_view' in selected_permissions,
                    'add': 'staff_shift_add' in selected_permissions,
                    'change': 'staff_shift_change' in selected_permissions,
                },
            }
            
            role, created = Role.objects.get_or_create(
                name=role_name,
                defaults={
                    'description': role_description,
                    'permissions': permissions,
                    'created_by': request.user
                }
            )
            
            if not created:
                role.description = role_description
                role.permissions = permissions
                role.save()
            
            # Sync PermissionMatrix with the role's permissions so checks reflect UI
            try:
                from .models import PermissionMatrix
                def sync_matrix(model_name, perms_dict):
                    matrix, _ = PermissionMatrix.objects.get_or_create(role=role, model_name=model_name)
                    matrix.can_view = bool(perms_dict.get('view'))
                    matrix.can_add = bool(perms_dict.get('add')) or bool(perms_dict.get('generate'))
                    matrix.can_change = bool(perms_dict.get('change')) or bool(perms_dict.get('manage'))
                    matrix.can_delete = bool(perms_dict.get('delete'))
                    matrix.can_export = bool(perms_dict.get('export'))
                    matrix.can_audit = bool(perms_dict.get('audit'))
                    matrix.save()
                sync_matrix('Member', permissions.get('Member', {}))
                sync_matrix('PaymentHistory', permissions.get('PaymentHistory', {}))
                sync_matrix('MemberMembership', permissions.get('MemberMembership', {}))
                sync_matrix('MemberPlan', permissions.get('MemberPlan', {}))
                sync_matrix('AttendanceRecord', permissions.get('AttendanceRecord', {}))
                sync_matrix('Lead', permissions.get('Lead', {}))
                sync_matrix('Employee', permissions.get('Employee', {}))
                sync_matrix('StaffShift', permissions.get('StaffShift', {}))
                sync_matrix('AuditLog', permissions.get('AuditLog', {}))
                sync_matrix('ActivityLog', permissions.get('ActivityLog', {}))
                # Map manage permissions for Role/UserRole models
                sync_matrix('Role', permissions.get('Role', {}))
                sync_matrix('UserRole', permissions.get('UserRole', {}))
            except Exception:
                messages.warning(
                    request,
                    'Access level saved, but some detailed permissions may need a refresh. Please review the Access Levels screen.',
                )
            
            messages.success(request, f"Role '{role_name}' {'created' if created else 'updated'} successfully.")
        except Exception as e:
            from members.utils.client_messages import client_safe_error
            messages.error(request, client_safe_error(e, action='save this access level'))
        
        return redirect('members:role_management')
    
    return render(request, 'members/role_management.html', {
        'roles': roles,
    })

@login_required
def user_roles(request):
    """User role assignment interface."""
    if not has_model_permission(request.user, 'UserRole', 'manage'):
        raise PermissionDenied("You do not have permission to manage user roles.")
    
    from django.contrib.auth.models import User
    from gym_manager.brand import is_developer_account

    # Never show developer accounts in client-facing access UI
    visible_users = [
        u for u in User.objects.filter(is_active=True).order_by('username')
        if not is_developer_account(u) and not (u.username or '').startswith('__pending_')
    ]
    visible_user_ids = [u.id for u in visible_users]

    users = visible_users
    roles = Role.objects.filter(is_active=True).order_by('name')
    user_roles = (
        UserRole.objects
        .select_related('user', 'role', 'assigned_by')
        .filter(user_id__in=visible_user_ids)
        .order_by('-assigned_at')
    )
    
    if request.method == 'POST':
        # Handle role assignment
        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        action = request.POST.get('action')
        
        try:
            user = User.objects.get(id=user_id)
            if is_developer_account(user):
                messages.error(request, "That account cannot be managed here.")
                return redirect('members:user_roles')
            role = Role.objects.get(id=role_id)
            
            if action == 'assign':
                user_role, created = UserRole.objects.get_or_create(
                    user=user,
                    role=role,
                    defaults={'assigned_by': request.user}
                )
                if created:
                    messages.success(request, f"Role '{role.name}' assigned to {user.username}.")
                else:
                    messages.info(request, f"User {user.username} already has role '{role.name}'.")
            elif action == 'remove':
                UserRole.objects.filter(user=user, role=role).delete()
                messages.success(request, f"Role '{role.name}' removed from {user.username}.")
        except Exception as e:
            from members.utils.client_messages import client_safe_error
            messages.error(request, client_safe_error(e, action='update user access'))
        
        return redirect('members:user_roles')
    
    return render(request, 'members/user_roles.html', {
        'users': users,
        'roles': roles,
        'user_roles': user_roles,
    })

def _build_invoice_context(payment):
    """Shared invoice template context for view + email."""
    from django.db.models import Sum
    from decimal import Decimal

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
                'date': refund.payment_date.strftime('%d/%m/%Y') if refund.payment_date else 'N/A',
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
        bill_no = f"REF-{payment.pk:03d}"
    else:
        period = payment.period
        payment_method = payment.payment_method or 'CASH'
        display_amount = payment.amount or Decimal('0')
        bill_no = f"{payment.pk:03d}"

    invoice_data = {
        'client_name': member.name,
        'payment_mode': payment_method,
        'bill_no': bill_no,
        'start_date': period.start_date.strftime('%d/%m/%y') if period else 'N/A',
        'end_date': period.end_date.strftime('%d/%m/%y') if period else 'N/A',
        'particulars': f"Reg. No - {member.reg_no}",
        'rate': f"{display_amount:,.0f}",
        'amount': f"{display_amount:,.0f}",
        'remarks': f"{display_amount:,.0f}/-",
        'invoice_amount': f"{display_amount:,.0f}",
        'invoice_date': timezone.now().strftime('%d/%m/%Y'),
        'is_refund': is_refund,
        'refund_info': refund_info,
        'member': member,
        'payment': payment,
        'member_email': member.email,
    }

    from gym_manager.brand import brand_context
    from members.utils.invoice_pdf import logo_data_uri, signature_data_uri
    gym = brand_context()
    invoice_data['gym'] = gym
    invoice_data['logo_data_uri'] = logo_data_uri(gym.get('logo') or '')
    invoice_data['signature_data_uri'] = signature_data_uri(gym.get('signature') or '')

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

    return invoice_data


@login_required
def generate_invoice(request, pk, payment_pk):
    """Generate a professional invoice for a payment."""
    if not has_model_permission(request.user, 'PaymentHistory', 'invoice'):
        raise PermissionDenied("You do not have permission to view invoices.")

    from members.utils.whatsapp import is_renewal_invoice, whatsapp_api_ready

    payment = get_object_or_404(PaymentHistory, pk=payment_pk, member_id=pk)
    member = payment.member
    invoice_data = _build_invoice_context(payment)
    invoice_data['for_email'] = False
    invoice_data['email_send_success'] = request.session.pop('invoice_email_sent', None)
    invoice_data['email_send_error'] = request.session.pop('invoice_email_error', None)
    invoice_data['whatsapp_send_success'] = request.session.pop('invoice_whatsapp_sent', None)
    invoice_data['whatsapp_send_error'] = request.session.pop('invoice_whatsapp_error', None)
    invoice_data['whatsapp_api_ready'] = whatsapp_api_ready()
    invoice_data['member_phone'] = member.phone or ''
    invoice_data['invoice_is_renewal'] = (
        False if payment.refers_to_id else is_renewal_invoice(member, payment)
    )
    invoice_data['offer_whatsapp'] = bool(
        request.session.pop('offer_invoice_whatsapp', False)
    )

    log_activity(
        user=request.user,
        action='Invoice Generated',
        description=f'Generated invoice for payment #{payment.pk} of member {member.name}',
        request=request,
    )
    return render(request, 'members/invoice.html', invoice_data)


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
        html_to_pdf,
        member_rules_pdf_bytes,
        MEMBER_RULES_ATTACHMENT_NAME,
    )

    payment = get_object_or_404(PaymentHistory, pk=payment_pk, member_id=pk)
    member = payment.member

    if not member.email:
        request.session['invoice_email_error'] = 'Member has no email address on file.'
        return redirect('members:generate_invoice', pk=pk, payment_pk=payment_pk)

    if not client_email_ready():
        request.session['invoice_email_error'] = (
            'Invoice email is not configured. On web set RESEND_API_KEY and '
            'RESEND_FROM_EMAIL (verified domain); on desk set CLIENT_EMAIL_* in .env.'
        )
        return redirect('members:generate_invoice', pk=pk, payment_pk=payment_pk)

    try:
        invoice_data = _build_invoice_context(payment)
        invoice_data['for_email'] = True
        invoice_data['email_send_success'] = None
        invoice_data['email_send_error'] = None
        html_content = render_to_string('members/invoice_email.html', invoice_data, request=request)
        try:
            pdf_bytes = html_to_pdf(html_content)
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
        request.session['invoice_email_error'] = (
            f'Failed to send invoice email ({friendly_client_smtp_error(e)}).'
        )

    return redirect('members:generate_invoice', pk=pk, payment_pk=payment_pk)


@login_required
@require_POST
def send_invoice_whatsapp(request, pk, payment_pk):
    """Send invoice PDF via WhatsApp Cloud API (welcome or renewal template)."""
    if not has_model_permission(request.user, 'PaymentHistory', 'invoice'):
        raise PermissionDenied('You do not have permission to send invoices.')

    from django.template.loader import render_to_string
    from members.utils.invoice_pdf import html_to_pdf
    from members.utils.whatsapp import send_invoice_whatsapp as send_wa_invoice, whatsapp_api_ready

    payment = get_object_or_404(PaymentHistory, pk=payment_pk, member_id=pk)
    member = payment.member
    redirect_to = reverse('members:generate_invoice', args=[pk, payment_pk])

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
        invoice_data = _build_invoice_context(payment)
        invoice_data['for_email'] = True
        invoice_data['email_send_success'] = None
        invoice_data['email_send_error'] = None
        html_content = render_to_string('members/invoice_email.html', invoice_data, request=request)
        try:
            pdf_bytes = html_to_pdf(html_content)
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


@login_required
def member_plan_generate(request, pk):
    """Collect body inputs, compute macros, generate AI plan, save plan."""
    from members.plan_math import compute_health_targets, SOURCES, DISCLAIMER
    from members.groq_plans import generate_plan_content, PlanError, check_internet

    member = get_object_or_404(Member, pk=pk)
    can_generate = has_model_permission(request.user, 'MemberPlan', 'generate')
    can_view = has_model_permission(request.user, 'MemberPlan', 'view')
    if not (can_generate or can_view):
        raise PermissionDenied('You do not have permission to access member plans.')

    profile = MemberBodyProfile.objects.filter(member=member).first()
    recent_plans = MemberPlan.objects.filter(member=member)[:10]
    online = check_internet()
    groq_configured = bool((getattr(settings, 'GROQ_API_KEY', None) or '').strip())
    plan_api_configured = groq_configured
    plan_error = None
    health_preview = None

    if request.method == 'POST':
        if not can_generate:
            raise PermissionDenied('You do not have permission to generate member plans.')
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
                plan_json, model_used = generate_plan_content(
                    member_name=member.name,
                    body=body,
                    health_targets=health_preview,
                )
            except PlanError as exc:
                plan_error = {'code': exc.code, 'message': exc.message}
            else:
                body_profile = form.save(commit=False)
                body_profile.member = member
                body_profile.save()
                plan = MemberPlan.objects.create(
                    member=member,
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
                    reason=f'Generated fitness plan for {member.reg_no} - {member.name}',
                )
                log_activity(
                    user=request.user,
                    action='Member Plan Generated',
                    description=f'Generated plan #{plan.pk} for {member.name}',
                    request=request,
                )
                messages.success(request, 'Plan generated and saved.')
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
def member_plan_detail(request, pk, plan_pk):
    """View a saved member plan (works offline)."""
    from members.plan_math import SOURCES, DISCLAIMER
    from members.utils.plan_export import build_full_plan_text, normalize_plan_content, whatsapp_chat_url
    from gym_manager.brand import brand_context

    if not has_model_permission(request.user, 'MemberPlan', 'view'):
        raise PermissionDenied('You do not have permission to view member plans.')

    member = get_object_or_404(Member, pk=pk)
    plan = get_object_or_404(MemberPlan, pk=plan_pk, member_id=pk)
    health = plan.health_targets or {}
    gym = brand_context()
    gym_label = gym.get('name') or gym.get('short_name') or 'SHG'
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
    """Download plan as PDF."""
    if not has_model_permission(request.user, 'MemberPlan', 'export'):
        raise PermissionDenied('You do not have permission to download member plans.')

    from members.utils.plan_export import plan_pdf_filename

    member = get_object_or_404(Member, pk=pk)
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
    """Download plan as Word (.docx)."""
    if not has_model_permission(request.user, 'MemberPlan', 'export'):
        raise PermissionDenied('You do not have permission to download member plans.')

    from members.utils.plan_export import build_plan_docx_bytes, plan_docx_filename
    from gym_manager.brand import brand_context

    member = get_object_or_404(Member, pk=pk)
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

    member = get_object_or_404(Member, pk=pk)
    plan = get_object_or_404(MemberPlan, pk=plan_pk, member_id=pk)

    if request.method != 'POST':
        return redirect('members:member_plan_detail', pk=pk, plan_pk=plan_pk)

    if not member.email:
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
            cc_gym=True,
            tags=['plan'],
            metadata={
                'type': 'plan',
                'member_id': member.pk,
                'reg_no': member.reg_no,
                'plan_id': plan.pk,
            },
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

