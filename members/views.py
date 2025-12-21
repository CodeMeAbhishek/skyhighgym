import io
import zipfile
import re
import os
import tempfile
import random
from datetime import timedelta, date, datetime
from urllib.parse import quote
import json

from django.utils import timezone
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.urls import reverse_lazy, reverse
from django.conf import settings
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.core.exceptions import PermissionDenied
from django.contrib.auth.mixins import LoginRequiredMixin
from django_filters.views import FilterView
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

from .models import Member, MemberMembership, PaymentHistory, BackupEvent, AuditLog, ActivityLog, Role, UserRole, PermissionMatrix
from .forms import MemberForm, PaymentHistoryForm, RenewalForm, PaymentRefundForm, EditMembershipForm, TransferMembershipForm
from .filters import MemberFilter, DueRenewalMemberFilter, ExpiredMemberFilter, ActiveMemberFilter
from members import excel_utils as members_utils
from members.utils.email_helpers import get_admin_emails, get_backup_emails
from .membership_utils import get_membership_status_data, get_member_list_annotations, get_member_list_queryset_filters
import pyzipper
import msoffcrypto
from .custom_login_view import custom_login_view
from .audit_utils import log_audit, log_activity, audit_action, track_user_activity
from .enhanced_permissions import has_model_permission

# Global helper function for natural sorting
def natural_sort_key(s):
    if s is None: # Handle None reg_no if it can occur
        return []
    return [int(text) if text.isdigit() else text.lower() for text in re.split('([0-9]+)', str(s))]

# Create your views here.

# Use FilterView for the list view
class MemberListView(LoginRequiredMixin, FilterView):
    model = Member
    template_name = 'members/member_list.html'
    context_object_name = 'members'
    paginate_by = 10
    login_url = '/accounts/login/'  # Redirect to custom login page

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
        sort_by = self.request.GET.get('sort') # Define sort_by here

        # Custom reg_no ordering: A, B, C, D, E series first, then UQ, then numeric series
        queryset = queryset.annotate(
            reg_no_order=Case(
                When(reg_no__startswith='A', then=Value(0)),        # A series
                When(reg_no__startswith='B', then=Value(0)),        # B series
                When(reg_no__startswith='C', then=Value(0)),        # C series
                When(reg_no__startswith='D', then=Value(0)),        # D series
                When(reg_no__startswith='E', then=Value(0)),        # E series
                When(reg_no__contains='UQ-', then=Value(1)),        # UQ series
                When(reg_no__regex=r'^[0-9]+$', then=Value(2)),     # Numeric only
                default=Value(3),
                output_field=IntegerField()
            ),
            reg_no_numeric=Case(
                When(reg_no__regex=r'^[0-9]+$', then=Cast('reg_no', IntegerField())),
                When(reg_no__contains='UQ-', then=Cast(Replace('reg_no', Value('UQ-'), Value('')), IntegerField())),
                When(reg_no__startswith='A', then=Cast(Replace('reg_no', Value('A'), Value('')), IntegerField())),
                When(reg_no__startswith='B', then=Cast(Replace('reg_no', Value('B'), Value('')), IntegerField())),
                When(reg_no__startswith='C', then=Cast(Replace('reg_no', Value('C'), Value('')), IntegerField())),
                When(reg_no__startswith='D', then=Cast(Replace('reg_no', Value('D'), Value('')), IntegerField())),
                When(reg_no__startswith='E', then=Cast(Replace('reg_no', Value('E'), Value('')), IntegerField())),
                default=Value(0),
                output_field=IntegerField()
            )
        )

        # Common prefetch for all views to optimize access to memberships
        queryset = queryset.prefetch_related(
            Prefetch('memberships', queryset=MemberMembership.objects.order_by('-end_date')),
            'payments'
        )

        # Use centralized membership annotations
        annotations = get_member_list_annotations()
        queryset = queryset.annotate(**annotations)

        # Apply page-specific filters using centralized utility
        filters = get_member_list_queryset_filters(page_type, self.request.GET.get('months'))
        if filters:
            queryset = queryset.filter(**filters)

        # Apply user-selected sorting if provided
        if sort_by in ['name', '-name', 'membership_plan', '-membership_plan', 'reg_no', '-reg_no']:
            queryset = queryset.order_by(sort_by)
        elif sort_by in ['membership_end_date', '-membership_end_date']:
             # Sort by the nearest expiring date when requested
            sort_order = '' if sort_by.startswith('-') else '-'
            queryset = queryset.order_by(f'{sort_order}nearest_expiring_date')
        elif page_type in ['active', 'renewal']:
            # For Active and Renewal pages: sort by nearest expiring date (closest first)
            if not sort_by:
                queryset = queryset.order_by('nearest_expiring_date')
        elif page_type == 'expired':
            # For Expired pages: sort by latest past end date (most recently expired first)
            if not sort_by:
                queryset = queryset.order_by('-latest_past_end_any')
        elif not page_type or page_type not in ['expired', 'renewal', 'active']:
            if not sort_by:
                # Default ordering: numeric series first, then UQ, then A; within each group highest number first
                queryset = queryset.order_by('reg_no_order', '-reg_no_numeric')

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        
        # Get page type from extra_context if available, otherwise from query params
        extra_context = getattr(self, 'extra_context', None) or {}
        page_type = extra_context.get('page_type') or self.request.GET.get('status')
        
        context['current_sort'] = self.request.GET.get('sort', 'name')
        filter_params = self.request.GET.copy()
        if 'page' in filter_params:
            del filter_params['page']
            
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
                whatsapp_links[m.pk] = f"javascript:alert('Error generating WhatsApp link: {str(e)}');"
        
        context['whatsapp_links'] = whatsapp_links
        
        # Add birthday WhatsApp links for members with birthdays today
        birthday_whatsapp_links = {}
        today = timezone.now().date()
        for m in members:
            try:
                if m.dob and m.dob.day == today.day and m.dob.month == today.month:
                    birthday_whatsapp_links[m.pk] = get_whatsapp_birthday_link(m)
            except Exception as e:
                birthday_whatsapp_links[m.pk] = f"javascript:alert('Error generating birthday WhatsApp link: {str(e)}');"
        
        context['birthday_whatsapp_links'] = birthday_whatsapp_links
        context['today'] = today
        return context

class MemberDetailView(LoginRequiredMixin, DetailView):
    model = Member
    template_name = 'members/member_detail.html'
    context_object_name = 'member'
    login_url = '/accounts/login/'  # Redirect to custom login page

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        try:
            context['whatsapp_link'] = get_whatsapp_reminder_link(self.object)
        except Exception as e:
            # Fallback to an alert in case of unexpected errors
            context['whatsapp_link'] = f"javascript:alert('Error generating WhatsApp link: {str(e)}');"
        
        # Get current date for reference
        today = timezone.now().date()
        context['current_date'] = today
        context['today'] = today  # Also set 'today' for template compatibility
        
        # Build history purely from membership periods (newest first)
        periods = list(self.object.memberships.order_by('-start_date', '-pk'))
        history = []
        for p in periods:
            payment = self.object.payments.filter(payment_date=p.start_date).first()
            history.append({'period': p, 'payment': payment})
        context['renewal_history'] = history
        
        # Use centralized membership status utility
        membership_status = get_membership_status_data(self.object)
        context['membership_status'] = membership_status

        # Get the original membership data (the earliest Gym membership)
        original_membership = self.object.memberships.filter(
            membership_type='Gym', 
            program_type='GP'
        ).order_by('start_date').first()
        
        # Get the payment associated with the original membership
        original_payment = None
        if original_membership:
            # First try to find a payment with the exact start date
            original_payment = self.object.payments.filter(
                payment_date=original_membership.start_date,
                payment_type='GYM'
            ).first()
            
            # If no payment found with exact date, try to find the earliest payment
            if not original_payment:
                original_payment = self.object.payments.filter(
                    payment_type='GYM'
                ).order_by('payment_date').first()
        
        # If no membership found, try to find the earliest payment as a fallback
        elif not original_membership:
            original_payment = self.object.payments.order_by('payment_date').first()
            
        context['original_membership'] = original_membership
        context['original_payment'] = original_payment
        
        # Get payments with pagination (most recent first)
        from django.core.paginator import Paginator
        payments_qs = self.object.payments.order_by('-payment_date', '-id')
        paginator = Paginator(payments_qs, 10)  # Show 10 payments per page
        page_number = self.request.GET.get('page')
        page_obj = paginator.get_page(page_number)
        context['ordered_payments'] = page_obj
        
        # ---- Payment statistics for template (avoid queryset ops in templates) ----
        payments_qs = self.object.payments.all()
        successful_qs = payments_qs  # All payments are now considered successful
        refunds_count = payments_qs.filter(refers_to__isnull=False).count()  # Count refunds by refers_to field
        total_amount = successful_qs.aggregate(
            total=Coalesce(
                Sum('amount'),
                Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)),
                output_field=DecimalField(max_digits=12, decimal_places=2)
            )
        )['total'] or 0
        last_payment = payments_qs.order_by('-payment_date', '-id').first()
        payment_stats = {
            'total_count': payments_qs.count(),
            'total_amount': total_amount,
            'refunds_count': refunds_count,
            'last_payment_date': getattr(last_payment, 'payment_date', None),
        }
        context['payment_stats'] = payment_stats

        # Add original_start_date and original_end_date to context
        if original_membership:
            context['original_start_date'] = original_membership.start_date
            context['original_end_date'] = original_membership.end_date
        else:
            # Fallbacks are no longer available; leave blank
            context['original_start_date'] = None
            context['original_end_date'] = None

        # Build complete membership history list (both GP and PP)
        all_memberships = list(
            self.object.memberships.order_by('-start_date', '-pk')
        )
        context['all_memberships'] = all_memberships
        
        # Generate WhatsApp links for each membership
        membership_whatsapp_links = {}
        for membership in all_memberships:
            try:
                membership_whatsapp_links[membership.pk] = get_whatsapp_reminder_link_for_membership(self.object, membership)
            except Exception as e:
                membership_whatsapp_links[membership.pk] = f"javascript:alert('Error generating WhatsApp link: {str(e)}');"
        context['membership_whatsapp_links'] = membership_whatsapp_links
        
        # Get audit logs for this member
        from .models import AuditLog, ActivityLog
        from django.db.models import Q
        
        # Get audit logs related to this member (Member model, memberships, payments)
        member_audit_logs = AuditLog.objects.filter(
            Q(model_name='Member', object_id=str(self.object.pk)) |
            Q(model_name='MemberMembership', object_id__in=[str(m.pk) for m in all_memberships]) |
            Q(model_name='PaymentHistory', object_id__in=[str(p.pk) for p in self.object.payments.all()])
        ).select_related('changed_by').order_by('-changed_at')[:100]  # Limit to last 100 entries
        
        # Get activity logs related to this member
        member_activity_logs = ActivityLog.objects.filter(
            description__icontains=self.object.name
        ).select_related('user').order_by('-timestamp')[:50]  # Limit to last 50 entries
        
        context['member_audit_logs'] = member_audit_logs
        context['member_activity_logs'] = member_activity_logs

        return context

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
        member.save()
        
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
            pp_amount = form.cleaned_data.get('pp_amount')
            pp_rem_amount = form.cleaned_data.get('pp_rem_amount') if form.cleaned_data.get('pp_rem_amount') not in [None, ''] else 0
            pp_payment_method = form.cleaned_data.get('pp_payment_method', 'CASH')
            pp_transaction_id = form.cleaned_data.get('pp_transaction_id', '')
            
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
                'reg_no': member.reg_no,
            },
            user=self.request.user,
            request=self.request,
            reason=f"New member created via form"
        )
        
        # Log activity
        log_activity(
            user=self.request.user,
            action='Member Added',
            description=f'Added new member: {member.name} (Registration: {member.reg_no}, Contact: {member.phone or "Not provided"}, Email: {member.email or "Not provided"})',
            request=self.request
        )

        # Add success message
        messages.success(self.request, f"Member {member.name} created successfully with registration number {member.reg_no}")
        
        return super().form_valid(form)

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
        if not has_model_permission(request.user, 'Member', 'change'):
            raise PermissionDenied("You do not have permission to edit members.")
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        # For edit profile, we don't need membership-related kwargs
        # The form will handle personal information only
        return kwargs

    def get_context_data(self, **kwargs):
        # For edit profile, we only need basic context
        return super().get_context_data(**kwargs)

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
            
            # Save the member (personal information only)
            member.save()
            
            # Track what changed
            changes = []
            if old_name != member.name:
                changes.append(f"Name: {old_name} → {member.name}")
            if old_phone != member.phone:
                changes.append(f"Contact: {old_phone or 'Not provided'} → {member.phone or 'Not provided'}")
            if old_email != member.email:
                changes.append(f"Email: {old_email or 'Not provided'} → {member.email or 'Not provided'}")
            if old_dob != member.dob:
                old_dob_str = old_dob.strftime('%d-%m-%Y') if old_dob else 'Not provided'
                new_dob_str = member.dob.strftime('%d-%m-%Y') if member.dob else 'Not provided'
                changes.append(f"Date of Birth: {old_dob_str} → {new_dob_str}")
            
            change_summary = ", ".join(changes) if changes else "Profile information updated"
            
            # Log activity
            log_activity(
                user=self.request.user,
                action='Member Profile Updated',
                description=f'Updated profile for {member.name} (Reg: {member.reg_no}): {change_summary}',
                request=self.request
            )
            
            messages.success(self.request, f"Member {member.name}'s profile updated successfully!")
            return super().form_valid(form)
        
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

# Dashboard View
@login_required
def dashboard(request):
    today = timezone.now().date()
    seven_days_later = today + timedelta(days=7)
    seven_days_ago = today - timedelta(days=7)
    thirty_days_later = today + timedelta(days=30) 
    thirty_days_ago = today - timedelta(days=30) 
    six_months_ago = today - timedelta(days=180)
    twelve_months_ago = today - timedelta(days=365)

    # Key Metrics
    total_members = Member.objects.count()
    # Count renewals as additional periods beyond the first per member
    total_members_with_any_membership = MemberMembership.objects.values('member_id').distinct().count()
    total_renewals_count = MemberMembership.objects.count() - total_members_with_any_membership
    
    active_members_count = Member.objects.filter(
        memberships__start_date__lte=today,
        memberships__end_date__gte=today
    ).distinct().count()

    if total_members > 0:
        avg_renewals_per_member = total_renewals_count / total_members
    else:
        avg_renewals_per_member = 0

    expiring_soon_members_list = Member.objects.filter(
        memberships__end_date__gte=today,
        memberships__end_date__lte=seven_days_later
    ).annotate(
        actual_expiry_date=Min('memberships__end_date', filter=Q(memberships__end_date__gte=today) & Q(memberships__end_date__lte=seven_days_later))
    ).distinct().order_by('actual_expiry_date')[:10]

    # Recently added members: approximate by latest membership start date (any type)
    recently_added_members_list = Member.objects.filter(
        memberships__start_date__gte=seven_days_ago,
        memberships__start_date__lte=today
    ).order_by('-memberships__start_date').distinct()[:10]

    monthly_payment_activity = PaymentHistory.objects.filter(
        payment_date__gte=six_months_ago
    ).annotate(
        month=TruncMonth('payment_date')
    ).values('month').annotate(
        count=Count('id')
    ).order_by('month')

    recent_payments_list = PaymentHistory.objects.select_related('member').order_by('-payment_date')[:5]

    # Distribution of renewals per member (exclude the first period)
    renewal_distribution_data = (
        MemberMembership.objects.values('member_id')
        .annotate(periods=Count('id'))
        .annotate(renewals=F('periods') - Value(1))
        .values('renewals')
        .filter(renewals__gte=1)
        .annotate(total=Count('member_id'))
        .order_by('renewals')
    )

    # Recent renewals in last 30 days where the member had any prior membership (any type)
    prior_membership_qs = MemberMembership.objects.filter(
        member=OuterRef('member_id'),
        start_date__lt=OuterRef('start_date')
    ).exclude(pk=OuterRef('pk'))

    recent_renewals_list = (
        MemberMembership.objects.select_related('member')
        .filter(start_date__gte=thirty_days_ago)
        .annotate(has_prior=Exists(prior_membership_qs))
        .filter(has_prior=True)
        .order_by('-start_date')[:10]
    )
    
    # Backup: show last manual backup sent time using BackupEvent
    from types import SimpleNamespace
    from .models import BackupEvent
    latest_backup = BackupEvent.objects.order_by('-sent_at').first()
    backup_settings_obj = SimpleNamespace(last_backup_sent=latest_backup.sent_at) if latest_backup else None


    # Add chart data for members joined and revenue per month
    members_joined_monthly_data = list(
        MemberMembership.objects.filter(
            membership_type='Gym',
            start_date__gte=six_months_ago
        ).annotate(
            month=TruncMonth('start_date')
        ).values('month').annotate(
            count=Count('id')
        ).order_by('month')
    )
    # Revenue (non-JSON for table)
    revenue_monthly = list(
        PaymentHistory.objects.filter(  
            payment_date__gte=twelve_months_ago
        ).annotate(
            month=TruncMonth('payment_date')
        ).values('month').annotate( 
            total_amount=Coalesce(Sum('amount'), Value(0, output_field=DecimalField(max_digits=12, decimal_places=2)))
        ).order_by('month')
    )
    context = {
        'total_members': total_members,
        'total_renewals': total_renewals_count,
        'avg_renewals': f"{avg_renewals_per_member:.2f}",
        
        'expiring_soon_members': expiring_soon_members_list,
        'recently_added_members': recently_added_members_list,
        
        'monthly_payments': monthly_payment_activity,
        'recent_payments': recent_payments_list,
        
        'renewal_distribution': renewal_distribution_data,
        'recent_renewals': recent_renewals_list,
        
        'backup_settings': backup_settings_obj,

        'active_members_count': active_members_count,
        'expiring_soon_count': Member.objects.filter(memberships__end_date__gte=today, memberships__end_date__lte=thirty_days_later).distinct().count(),
        'pending_payments_count': Member.objects.filter(payments__rem_amount__gt=0).distinct().count(),
        'total_revenue': (PaymentHistory.objects.aggregate(total=Sum('amount'))['total'] or 0),
        'today': today,
        'members_joined_monthly_data': json.dumps(members_joined_monthly_data, default=str),
        # Keep chart-compatible JSON available but also provide table-ready list
        'revenue_monthly_data': json.dumps(revenue_monthly, default=str),
        'revenue_monthly': revenue_monthly,
        # Pass user permission info for role-based visibility
        'is_admin': request.user.is_superuser,
        'is_staff': request.user.is_staff and not request.user.is_superuser,
    }
    return render(request, 'members/dashboard.html', context)

# New View for Single Reminder
@login_required
def send_single_reminder(request, pk):
    member = get_object_or_404(Member, pk=pk)
    recipient_email = member.email
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')
    admin_email = getattr(settings, 'ADMIN_EMAIL', None)
    admin_emails = get_admin_emails()

    if not recipient_email or '@' not in recipient_email:
        messages.error(request, f"Cannot send reminder: Member '{member.name}' has invalid contact info ('{recipient_email}').")
        return redirect('members:member_list')

    context = {'member': member}
    try:
        # --- Part 1: Email to Member ---
        email_content = render_to_string('emails/expiry_reminder.txt', context).strip()
        subject_line, email_body = email_content.split('\n', 1)

        send_mail(
            subject=subject_line.replace('Subject: ', '').strip(),
            message=email_body.strip(),
            from_email=from_email,
            recipient_list=[recipient_email],
            fail_silently=False,
        )
        # More specific success message for member email
        messages.success(request, f"Member reminder sent successfully to {member.name} ({recipient_email}).")

        # --- Part 2: Email to Admins ---
        if admin_emails:
            admin_subject = f"Manual Reminder Sent: {member.name}"
            latest_gp = member.memberships.filter(membership_type='Gym').order_by('-end_date').first()
            latest_end = latest_gp.end_date if latest_gp else None
            admin_message = f"An expiry reminder was manually sent to {member.name} ({recipient_email}) by user {request.user.username}. Member expires on: {latest_end}."
            try:
                send_mail(
                    subject=admin_subject,
                    message=admin_message,
                    from_email=from_email,
                    recipient_list=admin_emails,
                    fail_silently=False, # Changed to False for debugging
                )
                # Add success message for admin email
                messages.info(request, f"Admin notification sent successfully to {len(admin_emails)} admin(s).")
            except Exception as e:
                 # Changed message tag to error for admin send failure
                 messages.error(request, f"Member reminder sent, but failed to send admin notification to {admin_email}: {e}")

    except Exception as e:
        messages.error(request, f"Failed to send reminder to {member.name}: {e}")

    # Redirect back to the referring page or member list
    referer_url = request.META.get('HTTP_REFERER', reverse_lazy('members:member_list'))
    return redirect(referer_url)

# View to manually trigger backup email
@login_required
def trigger_email_backup(request):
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
                messages.error(request, f"Error updating payment: {str(e)}")
    else:
        form = PaymentHistoryForm(instance=payment, member=payment.member, is_adding=False)
    
    return render(request, 'members/payment_form.html', {
        'form': form,
        'member': payment.member,
        'payment': payment
    })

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
                messages.error(request, f"Error adding payment: {str(e)}")
        else:
            # Form is invalid, show errors
            messages.error(request, "Please correct the errors below.")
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
    if not has_model_permission(request.user, 'PaymentHistory', 'change'):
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
                messages.error(request, f"Failed to record refund: {e}")
    else:
        form = PaymentRefundForm()

    return render(request, 'members/payment_refund_form.html', {
        'form': form,
        'member': original.member,
        'payment': original,
    })

@login_required
def renew_member(request, pk):
    if not has_model_permission(request.user, 'Member', 'change'):
        raise PermissionDenied("You do not have permission to renew members.")
    # Ensure the `request` object is passed correctly to the `renew_member` function
    if not request:
        raise ValueError("The `request` object is missing. Ensure it is passed correctly.")
        
    member = get_object_or_404(Member, pk=pk)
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
                
                if selected_program == 'GP':
                    plan = form.cleaned_data.get('plan')
                    months_duration = form.cleaned_data.get('months_duration') if plan == 'Custom' else None
                    renewal_start_date = form.cleaned_data.get('renewal_start_date')
                    renewal_end_date = form.cleaned_data.get('renewal_end_date')
                    amount = form.cleaned_data.get('amount', 0) if form.cleaned_data.get('amount') not in [None, ''] else 0
                    rem_amount = form.cleaned_data.get('rem_amount', 0) if form.cleaned_data.get('rem_amount') not in [None, ''] else 0
                    payment_method = form.cleaned_data.get('payment_method', 'CASH')
                    transaction_id = form.cleaned_data.get('transaction_id', '')
                    notes = form.cleaned_data.get('notes', '')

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
                        })

                    # Create a new Gym membership period instead of a separate renewal record
                    new_gp_period = MemberMembership.objects.create(
                        member=member,
                        membership_type='Gym',
                        plan=(f"{months_duration} Months" if plan == 'Custom' and months_duration else plan),
                        program_type='GP',
                        start_date=renewal_start_date,
                        end_date=renewal_end_date
                    )

                    # Create payment record for GP renewal using renewal start date
                    PaymentHistory.objects.create(
                        member=member,
                        period=new_gp_period,
                        payment_date=renewal_start_date,
                        amount=amount,
                        rem_amount=rem_amount,
                        payment_type='GYM',
                        payment_method=payment_method,
                        transaction_id=transaction_id,
                        notes=notes
                    )

                if selected_program == 'PP' and has_pp:
                    if form.cleaned_data.get('renew_pp'):
                        pp_plan = form.cleaned_data.get('pp_plan')
                        pp_start_date = form.cleaned_data.get('pp_start_date')
                        pp_end_date = form.cleaned_data.get('pp_end_date')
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
                        })
                            # Create a new PP membership period
                            new_pp_period = MemberMembership.objects.create(
                                member=member,
                                membership_type='Personal Programme',
                                plan=pp_plan,
                                program_type='PP',
                                start_date=pp_start_date,
                                end_date=pp_end_date
                            )
                            # Create or update payment for PP using PP start date
                            pp_payment = member.payments.filter(payment_type='PP', payment_date=pp_start_date).first()
                        if pp_amount not in [None, '']:
                            if pp_payment:
                                pp_payment.amount = pp_amount
                                pp_payment.rem_amount = pp_rem_amount
                                pp_payment.payment_date = pp_start_date
                                pp_payment.payment_method = pp_payment_method
                                pp_payment.transaction_id = pp_transaction_id
                                pp_payment.notes = pp_notes
                                pp_payment.save()
                            else:
                                # Use module-level PaymentHistory import
                                PaymentHistory.objects.create(
                                    member=member,
                                    period=new_pp_period,
                                    payment_date=pp_start_date,
                                    amount=pp_amount,
                                    rem_amount=pp_rem_amount,
                                    payment_type='PP',
                                    payment_method=pp_payment_method,
                                    transaction_id=pp_transaction_id,
                                    notes=pp_notes
                                )
                            messages.success(request, f"Personal Programme membership renewed successfully for {member.name}!")
                elif selected_program == 'PP' and not has_pp:
                    if form.cleaned_data.get('add_pp'):
                        pp_plan = form.cleaned_data.get('pp_plan')
                        pp_start_date = form.cleaned_data.get('pp_start_date')
                        pp_end_date = form.cleaned_data.get('pp_end_date')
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
                        })
                            new_pp_period = MemberMembership.objects.create(
                                member=member,
                                membership_type='Personal Programme',
                                plan=pp_plan,
                                program_type='PP',
                                start_date=pp_start_date,
                                end_date=pp_end_date
                            )
                            if pp_amount not in [None, '']:
                                PaymentHistory.objects.create(
                                    member=member,
                                    period=new_pp_period,
                                    payment_date=pp_start_date,
                                    amount=pp_amount,
                                    rem_amount=pp_rem_amount,
                                    payment_type='PP',
                                    payment_method=pp_payment_method,
                                    transaction_id=pp_transaction_id,
                                    notes=pp_notes
                                )
                
                messages.success(request, f"Membership renewed successfully for {member.name}")
                return redirect('members:member_detail', pk=pk)
            except Exception as e:
                messages.error(request, f"Failed to renew membership: {str(e)}")
        else:
            # Form is invalid, render with user-friendly messages
            if form.errors:
                # Build a concise, readable message for common fields
                readable_messages = []
                error_keys = set(form.errors.keys())
                if 'amount' in error_keys:
                    readable_messages.append("Please enter the payment amount.")
                if 'renewal_start_date' in error_keys:
                    readable_messages.append("Please select a valid renewal start date.")
                if 'renewal_end_date' in error_keys:
                    readable_messages.append("The end date must be after the start date.")
                if 'plan' in error_keys:
                    readable_messages.append("Please choose a membership plan.")
                if not readable_messages:
                    # Fallback to the raw errors if we don't have a mapping
                    import json
                    messages.error(request, f"Please fix the highlighted fields: {json.dumps(form.errors)}")
                else:
                    messages.error(request, " ".join(readable_messages))
            
            membership_status = get_membership_status_data(member)
            return render(request, 'members/renewal_form.html', {
                'form': form,
                'member': member,
                'has_pp': has_pp,
                'membership_status': membership_status,
            })
    else:
        # Get the latest membership plan
        latest_membership = member.memberships.filter(membership_type='Gym').order_by('-end_date').first()
        initial = {
            'plan': latest_membership.plan if latest_membership else 'Monthly',
            'renewal_start_date': today,
            'renewal_end_date': '',
        }
        if pp_membership:
            initial.update({
                'pp_plan': pp_membership.plan,
                'pp_start_date': pp_membership.start_date,
                'pp_end_date': pp_membership.end_date,
            })
            if pp_payment:
                initial.update({
                    'pp_amount': pp_payment.amount,
                    'pp_rem_amount': pp_payment.rem_amount,
                })
        form = RenewalForm(initial=initial)
    # Use centralized membership status utility for consistent data
    membership_status = get_membership_status_data(member)
    
    return render(request, 'members/renewal_form.html', {
        'form': form,
        'member': member,
        'has_pp': has_pp,
        'membership_status': membership_status,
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
        f"On this special day, the entire Vision Fitness GYM family wishes you a day filled with joy, happiness, and celebration!\n\n"
        f"Thank you for being a valuable member of our fitness community. Your dedication to your health and fitness journey is truly appreciated.\n\n"
        f"May your special day be as amazing as you are! Here's to another year of strength, growth, and success! 💪\n\n"
        f"Enjoy your day to the fullest!\n\n"
        f"With warm regards,\n"
        f"Vision Fitness GYM Team 🏋️‍♂️"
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
                f"Your {plan} at Vision Fitness GYM expired {days_expired} days ago on {membership_end_date.strftime('%d %b %Y')}.\n\n"
                f"We miss you at the gym! Please visit us soon to renew your membership and continue your fitness journey.\n\n"
                f"Contact us for special renewal offers.\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Thank you,\nVision Fitness GYM"
            )
        elif (membership_end_date - today).days <= 7:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"This is a friendly reminder that your {plan} at Vision Fitness GYM expires in {days_left} days on {membership_end_date.strftime('%d %b %Y')}.\n\n"
                f"To avoid any interruption in your fitness routine, please renew your membership before it expires.\n\n"
                f"Thank you for being a valued member!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Vision Fitness GYM"
            )
        else:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"Thank you for being a member at Vision Fitness GYM.\n\n"
                f"Your current {plan} expires on {membership_end_date.strftime('%d %b %Y')} ({days_left} days remaining).\n\n"
                f"We appreciate your continued support and commitment to your fitness journey!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Vision Fitness GYM"
            )
    else:
        message = (
            f"Hello {name},\n\n"
            f"Thank you for your interest in Vision Fitness GYM.\n\n"
            f"We'd like to help you set up your membership. Please visit us to discuss fitness plans that suit your needs.\n\n"
            f"Note: If you have already completed your membership setup, please kindly ignore this message.\n\n"
            f"Vision Fitness GYM"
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

    latest_gp = member.memberships.filter(membership_type='Gym').order_by('-end_date').first()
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
                f"Your {plan} at Vision Fitness GYM expired {days_expired} days ago on {membership_end_date.strftime('%d %b %Y')}.\n\n"
                f"We miss you at the gym! Please visit us soon to renew your membership and continue your fitness journey.\n\n"
                f"Contact us for special renewal offers.\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Thank you,\nVision Fitness GYM"
            )
        elif (membership_end_date - today).days <= 7:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"This is a friendly reminder that your {plan} at Vision Fitness GYM expires in {days_left} days on {membership_end_date.strftime('%d %b %Y')}.\n\n"
                f"To avoid any interruption in your fitness routine, please renew your membership before it expires.\n\n"
                f"Thank you for being a valued member!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Vision Fitness GYM"
            )
        else:
            days_left = (membership_end_date - today).days
            message = (
                f"Hello {name},\n\n"
                f"Thank you for being a member at Vision Fitness GYM.\n\n"
                f"Your current {plan} expires on {membership_end_date.strftime('%d %b %Y')} ({days_left} days remaining).\n\n"
                f"We appreciate your continued support and commitment to your fitness journey!\n\n"
                f"Note: If you have already renewed your membership, please kindly ignore this message.\n\n"
                f"Vision Fitness GYM"
            )
    else:
        message = (
            f"Hello {name},\n\n"
            f"Thank you for your interest in Vision Fitness GYM.\n\n"
            f"We'd like to help you set up your membership. Please visit us to discuss fitness plans that suit your needs.\n\n"
            f"Note: If you have already completed your membership setup, please kindly ignore this message.\n\n"
            f"Vision Fitness GYM"
        )

    try:
        url = f"https://web.whatsapp.com/send/?phone={phone}&text={quote(message)}"
        return url
    except Exception:
        return "javascript:alert('Error generating WhatsApp link. Try direct messaging.');"

# New OTP Views for Excel Download (Single set of these views now)
@login_required(login_url='/admin/login/')
def request_otp_for_excel_download(request):
    # Generate OTP and send to the specific notification email accounts
    EXCEL_OTP_EMAILS = ['visionfitness0605@gmail.com', 'Anshsharma0605@gmail.com']
    otp = random.randint(100000, 999999)
    request.session['excel_otp'] = str(otp)
    request.session['excel_otp_time'] = timezone.now().isoformat()
    try:
        send_mail(
            subject='Your OTP for Excel Download',
            message=f'Your OTP for downloading member data is: {otp}',
            from_email=getattr(settings, 'EMAIL_HOST_USER', getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')),
            recipient_list=EXCEL_OTP_EMAILS,
            fail_silently=False,
        )
        messages.info(request, f'An OTP has been sent to the configured email addresses.')
    except Exception as e:
        messages.error(request, f'Failed to send OTP: {e}')
        return redirect('members:member_list') # Or dashboard
    return render(request, 'members/excel_otp_form.html')

@login_required(login_url='/admin/login/')
def verify_otp_and_download_excel(request):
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
                include_payment_info_in_sheets=include_payment_info
            )
            excel_buffer.seek(0)
        except Exception as e:
            messages.error(request, f'Failed to generate Excel: {e}')
            return redirect('members:excel_options_form')

        # Encrypt the Excel file using msoffcrypto
        encrypted_buffer = io.BytesIO()
        office_file = msoffcrypto.OfficeFile(excel_buffer)
        office_file.encrypt(excel_password, outfile=encrypted_buffer)
        encrypted_buffer.seek(0)

        response = HttpResponse(
            encrypted_buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')
        response['Content-Disposition'] = f'attachment; filename="gym_members_export_{timestamp}.xlsx"'
        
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
            
            # Handle payment update if provided
            amount = form.cleaned_data.get('amount')
            rem_amount = form.cleaned_data.get('rem_amount', 0) or 0
            payment_method = form.cleaned_data.get('payment_method')
            transaction_id = form.cleaned_data.get('transaction_id')
            
            if amount is not None:
                # Find or create payment for this membership
                payment_type = 'GYM' if membership.program_type == 'GP' else 'PP'
                payment = PaymentHistory.objects.filter(
                    member=member,
                    payment_type=payment_type,
                    payment_date=membership.start_date
                ).first()
                
                if payment:
                    # Update existing payment
                    old_amount = payment.amount
                    payment.amount = amount
                    payment.rem_amount = rem_amount
                    payment.payment_method = payment_method
                    payment.transaction_id = transaction_id
                    payment.save()
                    messages.success(request, f"Payment updated: ₹{old_amount} → ₹{amount}")
                else:
                    # Create new payment
                    PaymentHistory.objects.create(
                        member=member,
                        payment_date=membership.start_date,
                        amount=amount,
                        rem_amount=rem_amount,
                        payment_method=payment_method,
                        transaction_id=transaction_id,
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
    if not has_model_permission(request.user, 'MemberMembership', 'change'):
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
    if not has_model_permission(request.user, 'ActivityLog', 'view'):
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
                    'change': 'member_change' in selected_permissions or 'member_renew' in selected_permissions or 'member_edit_profile' in selected_permissions,
                    'delete': 'member_delete' in selected_permissions,
                    'export': 'member_export' in selected_permissions,
                    'renew': 'member_renew' in selected_permissions,
                    'edit_profile': 'member_edit_profile' in selected_permissions,
                },
                'PaymentHistory': {
                    'view': 'payment_view' in selected_permissions or 'payment_invoice' in selected_permissions,
                    'add': 'payment_add' in selected_permissions,
                    'change': 'payment_change' in selected_permissions or 'payment_refund' in selected_permissions,
                    'delete': 'payment_delete' in selected_permissions,
                    'export': 'payment_export' in selected_permissions,
                    'refund': 'payment_refund' in selected_permissions,
                    'invoice': 'payment_invoice' in selected_permissions,
                },
                'MemberMembership': {
                    'view': 'membership_view' in selected_permissions,
                    'add': 'membership_add' in selected_permissions,
                    'change': 'membership_change' in selected_permissions or 'membership_convert' in selected_permissions,
                    'delete': 'membership_delete' in selected_permissions,
                    'export': 'membership_export' in selected_permissions,
                    'convert': 'membership_convert' in selected_permissions,
                },
                'AuditLog': {
                    'view': 'audit_view' in selected_permissions,
                    'export': 'audit_export' in selected_permissions,
                },
                'Role': {
                    'manage': 'role_manage' in selected_permissions,
                },
                'UserRole': {
                    'manage': 'user_manage' in selected_permissions,
                }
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
                    matrix.can_add = bool(perms_dict.get('add'))
                    matrix.can_change = bool(perms_dict.get('change')) or bool(perms_dict.get('manage'))
                    matrix.can_delete = bool(perms_dict.get('delete'))
                    matrix.can_export = bool(perms_dict.get('export'))
                    matrix.can_audit = bool(perms_dict.get('audit'))
                    matrix.save()
                sync_matrix('Member', permissions.get('Member', {}))
                sync_matrix('PaymentHistory', permissions.get('PaymentHistory', {}))
                sync_matrix('MemberMembership', permissions.get('MemberMembership', {}))
                sync_matrix('AuditLog', permissions.get('AuditLog', {}))
                # Map manage permissions for Role/UserRole models
                sync_matrix('Role', permissions.get('Role', {}))
                sync_matrix('UserRole', permissions.get('UserRole', {}))
            except Exception as e:
                messages.warning(request, f"Saved role, but failed to sync permission matrix: {e}")
            
            messages.success(request, f"Role '{role_name}' {'created' if created else 'updated'} successfully.")
        except Exception as e:
            messages.error(request, f"Error saving role: {e}")
        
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
    
    users = User.objects.all().order_by('username')
    roles = Role.objects.filter(is_active=True).order_by('name')
    user_roles = UserRole.objects.select_related('user', 'role', 'assigned_by').order_by('-assigned_at')
    
    if request.method == 'POST':
        # Handle role assignment
        user_id = request.POST.get('user_id')
        role_id = request.POST.get('role_id')
        action = request.POST.get('action')
        
        try:
            user = User.objects.get(id=user_id)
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
            messages.error(request, f"Error managing user role: {e}")
        
        return redirect('members:user_roles')
    
    return render(request, 'members/user_roles.html', {
        'users': users,
        'roles': roles,
        'user_roles': user_roles,
    })

@login_required
def generate_invoice(request, pk, payment_pk):
    """Generate a professional invoice for a payment."""
    if not has_model_permission(request.user, 'PaymentHistory', 'view'):
        raise PermissionDenied("You do not have permission to view invoices.")
    
    from django.utils import timezone
    from datetime import datetime
    from django.db.models import Sum
    from decimal import Decimal
    
    # Get the payment and member
    payment = get_object_or_404(PaymentHistory, pk=payment_pk, member_id=pk)
    member = payment.member
    
    # Check if this is a refund invoice
    is_refund = payment.refers_to is not None
    original_payment = payment.refers_to if is_refund else payment
    
    # Calculate refund information
    refund_info = None
    if is_refund:
        # Get all refunds for the original payment, ordered by date
        all_refunds = PaymentHistory.objects.filter(
            refers_to=original_payment
        ).order_by('payment_date', 'pk')
        
        # Calculate total refunded amount (including this refund)
        total_refunded = all_refunds.aggregate(
            total=Sum('amount')
        )['total'] or 0
        
        # Calculate net amount after all refunds
        original_amount = original_payment.amount
        net_amount = original_amount - total_refunded
        
        # Build refund details for display
        refund_details = []
        for idx, refund in enumerate(all_refunds, 1):
            refund_details.append({
                'number': idx,
                'date': refund.payment_date.strftime('%d/%m/%Y') if refund.payment_date else 'N/A',
                'amount': refund.amount,
                'notes': refund.notes or 'No notes',
                'is_current': refund.pk == payment.pk
            })
        
        refund_info = {
            'original_amount': original_amount,
            'total_refunded': total_refunded,
            'net_amount': net_amount,
            'refund_details': refund_details,
            'current_refund_amount': payment.amount
        }
        
        # Use original payment's period if available
        period = original_payment.period if original_payment.period else payment.period
        payment_method = original_payment.payment_method or payment.payment_method or 'CASH'
    else:
        period = payment.period
        payment_method = payment.payment_method or 'CASH'
    
    # Generate invoice data
    if is_refund:
        # For refund invoices, show net amount after all refunds
        display_amount = refund_info['net_amount'] or Decimal('0')
        bill_no = f"REF-{payment.pk:03d}"
    else:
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
    }
    # Compute duration label from membership dates (use period from original payment for refunds)
    try:
        duration_text = None
        period_for_duration = period if period else (payment.period if not is_refund else None)
        if period_for_duration and getattr(period_for_duration, 'start_date', None) and getattr(period_for_duration, 'end_date', None):
            start = period_for_duration.start_date
            end = period_for_duration.end_date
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
        invoice_data['duration_label'] = duration_text or ''
    except Exception:
        invoice_data['duration_label'] = ''
    # Add program type label (GP/PP) if available (use period from original payment for refunds)
    try:
        program_label = None
        period_for_program = period if period else (payment.period if not is_refund else None)
        if period_for_program:
            m = period_for_program
            if getattr(m, 'program_type', '') == 'PP' or getattr(m, 'membership_type', '') == 'Personal Programme':
                program_label = 'Personal Programme (PP)'
            else:
                program_label = 'General Programme (GP)'
        invoice_data['program_label'] = program_label or 'General Programme (GP)'
    except Exception:
        invoice_data['program_label'] = 'General Programme (GP)'
    
    # Add tax information if needed (optional)
    # For now, we'll keep it simple without taxes
    # You can uncomment and modify these if you need tax calculations
    # taxable_amount = payment.amount / 1.18  # Assuming 18% GST
    # cgst = taxable_amount * 0.09
    # sgst = taxable_amount * 0.09
    # igst = taxable_amount * 0.18
    # round_off = payment.amount - (taxable_amount + cgst + sgst)
    
    # Log the invoice generation
    log_activity(
        user=request.user,
        action='Invoice Generated',
        description=f'Generated invoice for payment #{payment.pk} of member {member.name}',
        request=request
    )
    
    return render(request, 'members/invoice.html', invoice_data)

