from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Q, Count, Avg, Sum, F
from django.utils import timezone
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models.functions import TruncMonth, TruncDay
from datetime import date, datetime, timedelta
import json

from .models import (
    Lead, LeadInteraction, LeadTask, LeadFollowUp, LeadConversion,
    CRMNote, LeadSource, LeadStatus, CRMSettings,
    TrialSlot, TrialBooking,
)
from .forms import (
    LeadForm, LeadInteractionForm, LeadTaskForm, LeadFollowUpForm,
    FollowUpResponseForm,
    CRMNoteForm, LeadSearchForm, LeadConversionForm, CRMSettingsForm,
    TrialSlotCreateForm, TrialBookLeadForm,
)
from .user_choices import assignable_users_queryset
from .utils.notify import notify_lead_assigned, notify_lead_received, notify_task_assigned
from members.models import Member
from members.audit_utils import log_audit, log_activity
from .permissions import LeadPermissionMixin, require_lead_permission
from members.enhanced_permissions import (
    can_new_member_sale,
    can_renew_member_sale,
    has_model_permission,
)


class LeadListView(LoginRequiredMixin, LeadPermissionMixin, ListView):
    """List view for leads with filtering and search"""
    model = Lead
    queryset = Lead.objects.all()
    template_name = 'crm/lead_list.html'
    context_object_name = 'leads'
    paginate_by = 20
    lead_permission = 'view'

    def get_paginate_by(self, queryset):
        raw = (self.request.GET.get('per_page') or '20').strip()
        try:
            n = int(raw)
        except ValueError:
            n = 20
        return max(5, min(n, 100))
    
    def get_queryset(self):
        from crm.bootstrap import ensure_crm_defaults
        ensure_crm_defaults()

        # GymOWl sorts by enquiry id DESC; imported rows use gymowl_enquiry_id
        queryset = (
            Lead.objects.select_related('source', 'status', 'assigned_to')
            .order_by(F('gymowl_enquiry_id').desc(nulls_last=True), '-created_at', '-pk')
        )
        
        # Apply filters
        search = self.request.GET.get('search')
        status = self.request.GET.get('status')
        source = self.request.GET.get('source')
        priority = self.request.GET.get('priority')
        score_tier = self.request.GET.get('score_tier')
        assigned_to = self.request.GET.get('assigned_to')
        date_from = self.request.GET.get('date_from')
        date_to = self.request.GET.get('date_to')
        gender = (self.request.GET.get('gender') or '').strip()
        trial_booked = (self.request.GET.get('trial_booked') or '').strip().lower()
        
        if search:
            queryset = queryset.filter(
                Q(first_name__icontains=search) |
                Q(last_name__icontains=search) |
                Q(email__icontains=search) |
                Q(phone__icontains=search) |
                Q(lead_id__icontains=search)
            )
        
        if status:
            queryset = queryset.filter(status_id=status)
        
        if source:
            queryset = queryset.filter(source_id=source)
        
        if priority:
            queryset = queryset.filter(priority=priority)

        if score_tier:
            queryset = queryset.filter(score_tier=score_tier)
        
        if assigned_to:
            queryset = queryset.filter(assigned_to_id=assigned_to)
        
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)

        if gender in {'M', 'F', 'O'}:
            queryset = queryset.filter(gender=gender)

        if trial_booked == 'yes':
            queryset = queryset.filter(trial_booked=True)
        elif trial_booked == 'no':
            queryset = queryset.filter(trial_booked=False)

        # GymOWl /enquiry/list defaults to Open (enq_type=0)
        pipeline = (self.request.GET.get('pipeline') or '').strip().lower()
        if not pipeline and not status:
            pipeline = 'open'
        if pipeline == 'open':
            queryset = queryset.filter(
                converted_to_member__isnull=True,
                status__is_final=False,
            )
        elif pipeline == 'closed':
            queryset = queryset.filter(
                Q(converted_to_member__isnull=False) | Q(status__is_final=True)
            )
        elif pipeline == 'not_interested':
            queryset = queryset.filter(status__name__iexact='Not Interested')
        elif pipeline == 'call_done':
            queryset = queryset.filter(status__name__iexact='Call Done')
        elif pipeline == 'call_not_connected':
            queryset = queryset.filter(status__name__iexact='Call Not Connected')
        elif pipeline == 'all':
            pass
        
        return queryset
    
    def get_context_data(self, **kwargs):
        from crm.bootstrap import ensure_crm_defaults, PIPELINE_STATUS_NAMES
        ensure_crm_defaults()

        context = super().get_context_data(**kwargs)
        context['search_form'] = LeadSearchForm(self.request.GET)
        context['lead_sources'] = LeadSource.objects.filter(is_active=True)
        context['lead_statuses'] = LeadStatus.objects.all()
        context['users'] = assignable_users_queryset()
        context['per_page'] = self.get_paginate_by(None)
        
        # Add filter counts
        context['total_leads'] = Lead.objects.count()
        context['open_leads'] = Lead.objects.filter(
            converted_to_member__isnull=True, status__is_final=False
        ).count()
        context['new_leads'] = Lead.objects.filter(status__name__icontains='new').count()
        context['converted_leads'] = Lead.objects.filter(converted_to_member__isnull=False).count()
        context['closed_leads'] = Lead.objects.filter(
            Q(converted_to_member__isnull=False) | Q(status__is_final=True)
        ).count()
        stale_days = int(CRMSettings.get_settings().stale_lead_days or 7)
        stale_cutoff = timezone.now() - timedelta(days=stale_days)
        context['stale_leads'] = Lead.objects.filter(
            last_contacted__lt=stale_cutoff
        ).count()
        context['hot_leads'] = Lead.objects.filter(
            score_tier=Lead.SCORE_HOT, converted_to_member__isnull=True
        ).count()
        counts = {
            row['status_id']: row['c']
            for row in Lead.objects.values('status_id').annotate(c=Count('id'))
        }
        for s in context['lead_statuses']:
            s.lead_count = counts.get(s.id, 0)

        # GymOWl pipeline card counts
        pipeline_cards = []
        for name in PIPELINE_STATUS_NAMES:
            st = LeadStatus.objects.filter(name__iexact=name).first()
            pipeline_cards.append({
                'name': name,
                'count': counts.get(st.id, 0) if st else 0,
                'status_id': st.id if st else None,
                'slug': name.lower().replace(' ', '_'),
            })
        context['pipeline_cards'] = pipeline_cards
        open_n = context['open_leads']
        closed_n = context['closed_leads']
        denom = open_n + closed_n
        context['enquiry_ratio_pct'] = round((open_n / denom) * 100, 1) if denom else 0
        # Active pipeline chip (GymOWl defaults to Open)
        pipe = (self.request.GET.get('pipeline') or '').strip().lower()
        if not pipe and not self.request.GET.get('status'):
            pipe = 'open'
        context['active_pipeline'] = pipe
        # Named status actions for row menu (GymOWl parity)
        context['named_status_actions'] = list(
            LeadStatus.objects.filter(name__in=PIPELINE_STATUS_NAMES).order_by('order')
        )
        if has_model_permission(self.request.user, 'Lead', 'add'):
            context['add_form'] = LeadForm()

        # Page leads whose phone matches a member — only those get Renew before conversion
        context['renewable_lead_pks'] = _lead_pks_matching_member_phone(
            context.get('leads') or []
        )
        context['schedule_follow_up_form'] = LeadFollowUpForm()
        return context


class LeadDetailView(LoginRequiredMixin, LeadPermissionMixin, DetailView):
    """Detail view for individual leads"""
    model = Lead
    queryset = Lead.objects.all()
    template_name = 'crm/lead_detail.html'
    context_object_name = 'lead'
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        lead = self.get_object()
        
        # Get related data
        context['interactions'] = lead.interactions.select_related('created_by').order_by('-created_at')[:10]
        context['tasks'] = lead.tasks.select_related('assigned_to').order_by('due_date', 'priority')
        context['follow_ups'] = lead.follow_ups.order_by('scheduled_date')
        context['notes'] = lead.crm_notes.order_by('-created_at')[:5]
        
        # Forms for adding new data
        context['interaction_form'] = LeadInteractionForm()
        context['task_form'] = LeadTaskForm()
        context['follow_up_form'] = LeadFollowUpForm()
        context['note_form'] = CRMNoteForm()
        # Renew only when already joined or phone matches an existing member
        context['matched_member'] = _member_matching_lead_phone(lead)
        
        return context


class LeadCreateView(LoginRequiredMixin, LeadPermissionMixin, CreateView):
    lead_permission = 'add'
    """Create new lead"""
    model = Lead
    queryset = Lead.objects.all()
    form_class = LeadForm
    template_name = 'crm/lead_form.html'
    
    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f'Enquiry for {form.instance.full_name} saved.')
        
        # Log the lead creation
        log_audit(
            model_name='Lead',
            object_id=self.object.pk,
            action='CREATE',
            after_data={
                'lead_id': self.object.lead_id,
                'first_name': self.object.first_name,
                'last_name': self.object.last_name,
                'email': self.object.email,
                'phone': self.object.phone,
                'source_id': self.object.source_id,
                'status_id': self.object.status_id,
                'priority': self.object.priority,
                'assigned_to_id': self.object.assigned_to_id,
            },
            user=self.request.user,
            request=self.request,
            reason='Lead created via CRM'
        )
        
        # Log activity
        log_activity(
            user=self.request.user,
            action='Lead Created',
            description=f'Created new lead: {self.object.full_name} ({self.object.lead_id})',
            request=self.request
        )

        # CRM notifications (non-blocking)
        try:
            if self.object.assigned_to_id:
                notify_lead_assigned(self.object, self.object.assigned_to)
            notify_lead_received(self.object)
        except Exception:
            messages.warning(self.request, 'Enquiry saved, but the notification email could not be sent.')
        
        return response
    
    def get_success_url(self):
        next_url = (self.request.POST.get('next') or self.request.GET.get('next') or '').strip()
        if next_url.startswith('/'):
            return next_url
        return reverse('crm:lead_detail', kwargs={'pk': self.object.pk})


class LeadUpdateView(LoginRequiredMixin, LeadPermissionMixin, UpdateView):
    lead_permission = 'change'
    """Update existing lead"""
    model = Lead
    queryset = Lead.objects.all()
    form_class = LeadForm
    template_name = 'crm/lead_form.html'
    
    def form_valid(self, form):
        # Capture data before update
        lead = self.get_object()
        before_data = {
            'lead_id': lead.lead_id,
            'first_name': lead.first_name,
            'last_name': lead.last_name,
            'email': lead.email,
            'phone': lead.phone,
            'source_id': lead.source_id,
            'status_id': lead.status_id,
            'priority': lead.priority,
            'assigned_to_id': lead.assigned_to_id,
        }
        
        response = super().form_valid(form)
        messages.success(self.request, f'Enquiry for {form.instance.full_name} updated.')
        
        # Log the lead update
        log_audit(
            model_name='Lead',
            object_id=self.object.pk,
            action='UPDATE',
            before_data=before_data,
            after_data={
                'lead_id': self.object.lead_id,
                'first_name': self.object.first_name,
                'last_name': self.object.last_name,
                'email': self.object.email,
                'phone': self.object.phone,
                'source_id': self.object.source_id,
                'status_id': self.object.status_id,
                'priority': self.object.priority,
                'assigned_to_id': self.object.assigned_to_id,
            },
            user=self.request.user,
            request=self.request,
            reason='Lead updated via CRM'
        )
        
        # Log activity
        log_activity(
            user=self.request.user,
            action='Lead Updated',
            description=f'Updated lead: {self.object.full_name} ({self.object.lead_id})',
            request=self.request
        )

        # Notify new assignee when assignment changes (non-blocking)
        try:
            new_assignee_id = self.object.assigned_to_id
            if new_assignee_id and new_assignee_id != before_data.get('assigned_to_id'):
                notify_lead_assigned(self.object, self.object.assigned_to)
        except Exception:
            messages.warning(self.request, 'Enquiry updated, but the assignment email could not be sent.')
        
        return response
    
    def get_success_url(self):
        next_url = (self.request.POST.get('next') or self.request.GET.get('next') or '').strip()
        if next_url.startswith('/'):
            return next_url
        return reverse('crm:lead_detail', kwargs={'pk': self.object.pk})


class LeadDeleteView(LoginRequiredMixin, LeadPermissionMixin, DeleteView):
    lead_permission = 'delete'
    """Delete lead"""
    model = Lead
    queryset = Lead.objects.all()
    template_name = 'crm/lead_confirm_delete.html'

    def dispatch(self, request, *args, **kwargs):
        from django.core.exceptions import PermissionDenied

        from members.utils.gym_config import gym_config_allows

        if not gym_config_allows(request.user, 'allow_delete_enquiry'):
            raise PermissionDenied('Enquiry delete is turned off in Configuration.')
        return super().dispatch(request, *args, **kwargs)

    def get_success_url(self):
        return reverse('crm:lead_list')
    
    def form_valid(self, form):
        # Django 5 DeleteView never calls view.delete(); audit must run in form_valid.
        lead = self.object
        before_data = {
            'lead_id': lead.lead_id,
            'first_name': lead.first_name,
            'last_name': lead.last_name,
            'email': lead.email,
            'phone': lead.phone,
            'source_id': lead.source_id,
            'status_id': lead.status_id,
            'priority': lead.priority,
            'assigned_to_id': lead.assigned_to_id,
        }
        log_audit(
            model_name='Lead',
            object_id=lead.pk,
            action='DELETE',
            before_data=before_data,
            after_data=None,
            user=self.request.user,
            request=self.request,
            reason='Lead deleted via CRM'
        )
        log_activity(
            user=self.request.user,
            action='Lead Deleted',
            description=f'Deleted lead: {lead.full_name} ({lead.lead_id})',
            request=self.request
        )
        messages.success(self.request, f'Enquiry for {lead.full_name} deleted.')
        return super().form_valid(form)


@login_required
def lead_dashboard(request):
    """CRM Dashboard with analytics and overview"""
    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)
    require_lead_permission(request.user, 'view')
    today = timezone.now().date()
    week_ago = today - timedelta(days=7)
    month_ago = today - timedelta(days=30)
    
    # Basic metrics
    total_leads = Lead.objects.count()
    new_leads_this_week = Lead.objects.filter(created_at__date__gte=week_ago).count()
    converted_leads = Lead.objects.filter(converted_to_member__isnull=False).count()
    active_leads = Lead.objects.filter(status__is_final=False).count()
    
    # Lead status distribution
    status_distribution = Lead.objects.values('status__name').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Lead source distribution
    source_distribution = Lead.objects.values('source__name').annotate(
        count=Count('id')
    ).order_by('-count')
    
    # Recent leads
    recent_leads = Lead.objects.select_related('source', 'status', 'assigned_to').order_by('-created_at')[:10]
    
    stale_days = int(CRMSettings.get_settings().stale_lead_days or 7)
    stale_cutoff = timezone.now() - timedelta(days=stale_days)
    stale_leads = Lead.objects.filter(
        Q(last_contacted__lt=stale_cutoff) |
        Q(last_contacted__isnull=True, created_at__lt=stale_cutoff)
    ).order_by('-created_at')[:10]
    
    # Overdue tasks
    overdue_tasks = LeadTask.objects.filter(
        due_date__lt=timezone.now(),
        status__in=['PENDING', 'IN_PROGRESS']
    ).select_related('lead', 'assigned_to').order_by('due_date')
    
    # Upcoming follow-ups
    upcoming_follow_ups = LeadFollowUp.objects.filter(
        scheduled_date__gte=timezone.now(),
        completed=False
    ).select_related('lead', 'created_by').order_by('scheduled_date')[:10]
    
    # Monthly lead trends
    monthly_trends = Lead.objects.filter(
        created_at__date__gte=month_ago
    ).annotate(
        month=TruncMonth('created_at')
    ).values('month').annotate(
        count=Count('id')
    ).order_by('month')
    
    # Conversion rate
    conversion_rate = 0
    if total_leads > 0:
        conversion_rate = (converted_leads / total_leads) * 100
    
    context = {
        'total_leads': total_leads,
        'new_leads_this_week': new_leads_this_week,
        'converted_leads': converted_leads,
        'active_leads': active_leads,
        'conversion_rate': round(conversion_rate, 1),
        'status_distribution': status_distribution,
        'source_distribution': source_distribution,
        'recent_leads': recent_leads,
        'stale_leads': stale_leads,
        'overdue_tasks': overdue_tasks,
        'upcoming_follow_ups': upcoming_follow_ups,
        'monthly_trends': list(monthly_trends),
    }
    
    return render(request, 'crm/dashboard.html', context)


@login_required
def add_interaction(request, lead_id):
    require_lead_permission(request.user, 'change')
    """Add interaction to a lead"""
    lead = get_object_or_404(Lead.objects, pk=lead_id)
    
    if request.method == 'POST':
        form = LeadInteractionForm(request.POST)
        if form.is_valid():
            interaction = form.save(commit=False)
            interaction.lead = lead
            interaction.created_by = request.user
            interaction.save()
            
            # Log the interaction creation
            log_audit(
                model_name='LeadInteraction',
                object_id=interaction.pk,
                action='CREATE',
                after_data={
                    'lead_id': interaction.lead_id,
                    'interaction_type': interaction.interaction_type,
                    'subject': interaction.subject,
                    'description': interaction.description,
                    'outcome': interaction.outcome,
                    'next_action': interaction.next_action,
                    'created_by_id': interaction.created_by_id,
                },
                user=request.user,
                request=request,
                reason='Lead interaction recorded'
            )
            
            # Log activity
            log_activity(
                user=request.user,
                action='Lead Interaction Added',
                description=f'Added {interaction.get_interaction_type_display()} interaction for lead: {lead.full_name}',
                request=request
            )
            
            # Update lead's last contacted date
            lead.last_contacted = timezone.now()
            lead.save()
            
            messages.success(request, 'Contact noted.')
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = LeadInteractionForm()
    
    return redirect('crm:lead_detail', pk=lead_id)


@login_required
def add_task(request, lead_id):
    require_lead_permission(request.user, 'change')
    """Add task to a lead"""
    lead = get_object_or_404(Lead.objects, pk=lead_id)
    
    if request.method == 'POST':
        form = LeadTaskForm(request.POST)
        if form.is_valid():
            task = form.save(commit=False)
            task.lead = lead
            task.created_by = request.user
            task.save()
            
            # Log the task creation
            log_audit(
                model_name='LeadTask',
                object_id=task.pk,
                action='CREATE',
                after_data={
                    'lead_id': task.lead_id,
                    'title': task.title,
                    'description': task.description,
                    'priority': task.priority,
                    'status': task.status,
                    'due_date': task.due_date.isoformat() if task.due_date else None,
                    'assigned_to_id': task.assigned_to_id,
                    'created_by_id': task.created_by_id,
                },
                user=request.user,
                request=request,
                reason='Lead task created'
            )
            
            # Log activity
            log_activity(
                user=request.user,
                action='Lead Task Created',
                description=f'Created task "{task.title}" for lead: {lead.full_name}',
                request=request
            )

            try:
                notify_task_assigned(task)
            except Exception:
                messages.warning(request, 'Task saved, but the notification email could not be sent.')
            
            messages.success(request, 'Task added.')
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = LeadTaskForm()
    
    return redirect('crm:lead_detail', pk=lead_id)


@login_required
def add_follow_up(request, lead_id):
    require_lead_permission(request.user, 'schedule_followup')
    """Schedule follow-up for a lead"""
    lead = get_object_or_404(Lead.objects, pk=lead_id)
    
    if request.method == 'POST':
        form = LeadFollowUpForm(request.POST)
        if form.is_valid():
            follow_up = form.save(commit=False)
            follow_up.lead = lead
            follow_up.created_by = request.user
            follow_up.save()
            
            # Log the follow-up creation
            log_audit(
                model_name='LeadFollowUp',
                object_id=follow_up.pk,
                action='CREATE',
                after_data={
                    'lead_id': follow_up.lead_id,
                    'scheduled_date': follow_up.scheduled_date.isoformat() if follow_up.scheduled_date else None,
                    'notes': follow_up.notes,
                    'completed': follow_up.completed,
                    'created_by_id': follow_up.created_by_id,
                },
                user=request.user,
                request=request,
                reason='Lead follow-up scheduled'
            )
            
            # Log activity
            log_activity(
                user=request.user,
                action='Lead Follow-up Scheduled',
                description=f'Scheduled follow-up for lead: {lead.full_name} on {follow_up.scheduled_date}',
                request=request
            )
            
            messages.success(request, 'Follow-up scheduled.')
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = LeadFollowUpForm()
    
    next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('crm:lead_detail', pk=lead_id)


@login_required
def add_note(request, lead_id):
    require_lead_permission(request.user, 'change')
    """Add note to a lead"""
    lead = get_object_or_404(Lead.objects, pk=lead_id)
    
    if request.method == 'POST':
        form = CRMNoteForm(request.POST)
        if form.is_valid():
            note = form.save(commit=False)
            note.lead = lead
            note.created_by = request.user
            note.save()
            
            # Log the note creation
            log_audit(
                model_name='CRMNote',
                object_id=note.pk,
                action='CREATE',
                after_data={
                    'lead_id': note.lead_id,
                    'title': note.title,
                    'content': note.content,
                    'created_by_id': note.created_by_id,
                },
                user=request.user,
                request=request,
                reason='CRM note added'
            )
            
            # Log activity
            log_activity(
                user=request.user,
                action='CRM Note Added',
                description=f'Added note "{note.title}" for lead: {lead.full_name}',
                request=request
            )
            
            messages.success(request, 'Note saved.')
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = CRMNoteForm()
    
    return redirect('crm:lead_detail', pk=lead_id)


def _member_matching_lead_phone(lead):
    """Return existing Member whose phone matches the lead, if any."""
    if lead.converted_to_member_id:
        return lead.converted_to_member
    phone = (lead.phone or '').strip()
    if not phone:
        return None
    try:
        from members.utils.phone import normalize_member_phone
        phone = normalize_member_phone(phone)
    except Exception:
        pass
    if not phone:
        return None
    return Member.objects.filter(phone=phone).order_by('pk').first()


def _lead_pks_matching_member_phone(leads):
    """Lead PKs (unconverted) whose phone matches an existing Member."""
    from members.utils.phone import normalize_member_phone

    phone_to_lead_pks = {}
    for lead in leads:
        if getattr(lead, 'converted_to_member_id', None):
            continue
        raw = (lead.phone or '').strip()
        if not raw:
            continue
        try:
            phone = normalize_member_phone(raw)
        except Exception:
            phone = raw
        if not phone:
            continue
        phone_to_lead_pks.setdefault(phone, []).append(lead.pk)

    if not phone_to_lead_pks:
        return set()

    matched = set(
        Member.objects.filter(phone__in=phone_to_lead_pks.keys())
        .values_list('phone', flat=True)
    )
    pks = set()
    for phone in matched:
        pks.update(phone_to_lead_pks.get(phone) or [])
    return pks


@login_required
def convert_lead(request, lead_id):
    """Confirm conversion, then open member registration with lead pre-fill."""
    require_lead_permission(request.user, 'sale')
    from django.core.exceptions import PermissionDenied
    lead = get_object_or_404(Lead.objects, pk=lead_id)
    matched_member = _member_matching_lead_phone(lead)

    if lead.converted_to_member and not request.GET.get('force_fresh'):
        messages.info(
            request,
            f'This enquiry already joined as member '
            f'{lead.converted_to_member.name} (Reg. no. {lead.converted_to_member.reg_no}).',
        )
        return redirect('crm:lead_detail', pk=lead.pk)

    if request.method == 'POST':
        action = (request.POST.get('action') or 'fresh').strip().lower()
        if action == 'resale' and matched_member:
            return redirect('crm:lead_resale', lead_id=lead.pk)

        if not can_new_member_sale(request.user):
            if not has_model_permission(request.user, 'Member', 'add'):
                raise PermissionDenied('You do not have permission to add members.')
            raise PermissionDenied('You do not have permission to add membership periods.')

        log_audit(
            model_name='Lead',
            object_id=lead.pk,
            action='UPDATE',
            before_data={
                'converted_to_member_id': lead.converted_to_member_id,
                'converted_at': lead.converted_at.isoformat() if lead.converted_at else None,
            },
            after_data={'conversion_initiated': True},
            user=request.user,
            request=request,
            reason='Lead conversion initiated',
        )
        member_create_url = reverse('members:member_add')
        from urllib.parse import urlencode

        qs = urlencode({
            'name': lead.full_name,
            'phone': lead.phone or '',
            'email': lead.email or '',
            'lead_id': lead.pk,
            'from_lead': lead.pk,
        })
        return redirect(f'{member_create_url}?{qs}')

    return render(request, 'crm/convert_lead.html', {
        'lead': lead,
        'matched_member': matched_member,
    })


@login_required
def lead_resale(request, lead_id):
    """Enquiry → Renew: open Renew Membership for the matched / converted member."""
    require_lead_permission(request.user, 'sale')
    from django.core.exceptions import PermissionDenied
    if not can_renew_member_sale(request.user):
        if not has_model_permission(request.user, 'Member', 'renew'):
            raise PermissionDenied('You do not have permission to renew members.')
        raise PermissionDenied('You do not have permission to add membership periods.')

    lead = get_object_or_404(Lead.objects, pk=lead_id)
    member = _member_matching_lead_phone(lead)
    if not member:
        messages.warning(
            request,
            'No member matches this phone yet. Register them as a member first, '
            'then use Renew — or open Renew from an existing member profile.',
        )
        return redirect(f"{reverse('crm:convert_lead', kwargs={'lead_id': lead.pk})}?intent=renew")

    if not lead.converted_to_member_id:
        before = {
            'converted_to_member_id': None,
            'converted_at': None,
        }
        lead.converted_to_member = member
        lead.converted_at = timezone.now()
        # Prefer a Converted status if present
        converted_status = LeadStatus.objects.filter(name__icontains='convert').first()
        if converted_status:
            lead.status = converted_status
        lead.save()
        log_audit(
            model_name='Lead',
            object_id=lead.pk,
            action='UPDATE',
            before_data=before,
            after_data={
                'converted_to_member_id': member.pk,
                'converted_at': lead.converted_at.isoformat(),
                'via': 'enquiry_renew',
            },
            user=request.user,
            request=request,
            reason='Enquiry linked via Renew',
        )
        log_activity(
            user=request.user,
            action='Enquiry Renew',
            description=f'Opened renew for {member.name} from enquiry {lead.full_name}',
            request=request,
        )

    messages.info(
        request,
        f'Opening Renew Membership for {member.name} (from enquiry {lead.full_name}).',
    )
    return redirect('members:renew_member', pk=member.pk)


@login_required
def complete_task(request, task_id):
    require_lead_permission(request.user, 'change')
    """Mark task as completed"""
    task = get_object_or_404(LeadTask, pk=task_id)
    
    if request.method == 'POST':
        # Capture data before update
        before_data = {
            'status': task.status,
            'completed_at': task.completed_at.isoformat() if task.completed_at else None,
        }
        
        task.status = 'COMPLETED'
        task.completed_at = timezone.now()
        task.save()
        
        # Log the task completion
        log_audit(
            model_name='LeadTask',
            object_id=task.pk,
            action='UPDATE',
            before_data=before_data,
            after_data={
                'status': task.status,
                'completed_at': task.completed_at.isoformat() if task.completed_at else None,
            },
            user=request.user,
            request=request,
            reason='Lead task completed'
        )
        
        # Log activity
        log_activity(
            user=request.user,
            action='Lead Task Completed',
            description=f'Completed task "{task.title}" for lead: {task.lead.full_name}',
            request=request
        )
        
        messages.success(request, 'Task marked done.')
    
    return redirect('crm:lead_detail', pk=task.lead.pk)


@login_required
def complete_follow_up(request, follow_up_id):
    require_lead_permission(request.user, 'followup_done')
    """Mark follow-up as completed"""
    follow_up = get_object_or_404(LeadFollowUp, pk=follow_up_id)
    
    if request.method == 'POST':
        # Capture data before update
        before_data = {
            'completed': follow_up.completed,
            'completed_at': follow_up.completed_at.isoformat() if follow_up.completed_at else None,
            'completed_by_id': follow_up.completed_by_id,
        }
        
        follow_up.completed = True
        follow_up.completed_at = timezone.now()
        follow_up.completed_by = request.user
        follow_up.save()
        
        # Log the follow-up completion
        log_audit(
            model_name='LeadFollowUp',
            object_id=follow_up.pk,
            action='UPDATE',
            before_data=before_data,
            after_data={
                'completed': follow_up.completed,
                'completed_at': follow_up.completed_at.isoformat() if follow_up.completed_at else None,
                'completed_by_id': follow_up.completed_by_id,
            },
            user=request.user,
            request=request,
            reason='Lead follow-up completed'
        )
        
        # Log activity
        log_activity(
            user=request.user,
            action='Lead Follow-up Completed',
            description=f'Completed follow-up for lead: {follow_up.lead.full_name}',
            request=request
        )
        
        # Update lead's last contacted date
        follow_up.lead.last_contacted = timezone.now()
        follow_up.lead.save()
        
        messages.success(request, 'Follow-up marked done.')
        next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
        if next_url.startswith('/'):
            return redirect(next_url)
        referer = request.META.get('HTTP_REFERER') or ''
        if '/crm/follow-ups' in referer:
            return redirect('crm:follow_up_queue')
    
    return redirect('crm:lead_detail', pk=follow_up.lead.pk)


@login_required
@require_POST
def set_lead_status(request, pk):
    """Quick status change from enquiry list (GymOwl row-menu parity)."""
    require_lead_permission(request.user, 'change')
    lead = get_object_or_404(Lead.objects, pk=pk)
    status_id = request.POST.get('status_id')
    status = get_object_or_404(LeadStatus, pk=status_id)
    before = {'status_id': lead.status_id, 'status_name': lead.status.name}
    lead.status = status
    lead.save()
    log_audit(
        model_name='Lead',
        object_id=lead.pk,
        action='UPDATE',
        before_data=before,
        after_data={'status_id': lead.status_id, 'status_name': lead.status.name},
        user=request.user,
        request=request,
        reason='Enquiry status set from list',
    )
    messages.success(request, f'Status for {lead.full_name} set to {status.name}.')
    next_url = (request.POST.get('next') or '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('crm:lead_list')


@login_required
def crm_settings(request):
    """CRM settings management — owner-only (hidden from desk staff)."""
    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)
    settings = CRMSettings.get_settings()
    
    if request.method == 'POST':
        form = CRMSettingsForm(request.POST, instance=settings)
        if form.is_valid():
            form.save()
            messages.success(request, 'Enquiry settings saved.')
            return redirect('crm:settings')
    else:
        form = CRMSettingsForm(instance=settings)
    
    return render(request, 'crm/settings.html', {'form': form})


@login_required
def lead_analytics(request):
    from members.utils.owner_export import require_gym_settings_manager

    require_gym_settings_manager(request.user)
    require_lead_permission(request.user, 'view')
    """Lead analytics and reporting"""
    # Date range filters
    date_from = request.GET.get('date_from', (timezone.now().date() - timedelta(days=30)).strftime('%Y-%m-%d'))
    date_to = request.GET.get('date_to', timezone.now().date().strftime('%Y-%m-%d'))
    
    # Convert to date objects
    try:
        date_from = date.fromisoformat(date_from)
        date_to = date.fromisoformat(date_to)
    except ValueError:
        date_from = timezone.now().date() - timedelta(days=30)
        date_to = timezone.now().date()
    
    # Filter leads by date range
    leads = Lead.objects.filter(created_at__date__range=[date_from, date_to])
    
    # Get all leads for comparison (if no leads in date range, show all)
    all_leads = Lead.objects.all()
    if leads.count() == 0 and all_leads.count() > 0:
        leads = all_leads
        date_from = all_leads.order_by('created_at').first().created_at.date()
        date_to = all_leads.order_by('-created_at').first().created_at.date()
    
    # Analytics data
    analytics = {
        'total_leads': leads.count(),
        'converted_leads': leads.filter(converted_to_member__isnull=False).count(),
        'conversion_rate': 0,
        'active_leads': leads.filter(converted_to_member__isnull=True).count(),
        'leads_by_status': list(leads.values('status__name').annotate(count=Count('id'))),
        'leads_by_source': list(leads.values('source__name').annotate(count=Count('id'))),
        'leads_by_month': list(leads.annotate(month=TruncMonth('created_at')).values('month').annotate(count=Count('id')).order_by('month')),
        'leads_by_day': list(leads.annotate(day=TruncDay('created_at')).values('day').annotate(count=Count('id')).order_by('day')),
        'recent_leads': leads.order_by('-created_at')[:5],
        'top_sources': list(leads.values('source__name').annotate(count=Count('id')).order_by('-count')[:5]),
        'status_breakdown': list(leads.values('status__name', 'status__color').annotate(count=Count('id'))),
    }
    
    # Calculate conversion rate
    if analytics['total_leads'] > 0:
        analytics['conversion_rate'] = round((analytics['converted_leads'] / analytics['total_leads']) * 100, 1)
    
    # Add some sample data if no real data exists
    if analytics['total_leads'] == 0:
        analytics.update({
            'total_leads': 0,
            'converted_leads': 0,
            'conversion_rate': 0,
            'active_leads': 0,
            'leads_by_status': [],
            'leads_by_source': [],
            'leads_by_month': [],
            'leads_by_day': [],
            'recent_leads': [],
            'top_sources': [],
            'status_breakdown': [],
        })
    
    return render(request, 'crm/analytics.html', {
        'analytics': analytics,
        'date_from': date_from,
        'date_to': date_to
    })


def _apply_lead_list_filters(queryset, request):
    """Shared filters for list + export (GymOWl desk parity)."""
    search = (request.GET.get('search') or '').strip()
    status = request.GET.get('status')
    source = request.GET.get('source')
    priority = request.GET.get('priority')
    score_tier = request.GET.get('score_tier')
    assigned_to = request.GET.get('assigned_to')
    date_from = request.GET.get('date_from')
    date_to = request.GET.get('date_to')
    gender = request.GET.get('gender')
    trial_booked = request.GET.get('trial_booked')
    pipeline = (request.GET.get('pipeline') or '').strip().lower()

    if search:
        queryset = queryset.filter(
            Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
            | Q(email__icontains=search)
            | Q(phone__icontains=search)
            | Q(lead_id__icontains=search)
        )
    if status:
        queryset = queryset.filter(status_id=status)
    if source:
        queryset = queryset.filter(source_id=source)
    if priority:
        queryset = queryset.filter(priority=priority)
    if score_tier:
        queryset = queryset.filter(score_tier=score_tier)
    if assigned_to:
        queryset = queryset.filter(assigned_to_id=assigned_to)
    if date_from:
        queryset = queryset.filter(created_at__date__gte=date_from)
    if date_to:
        queryset = queryset.filter(created_at__date__lte=date_to)
    if gender:
        queryset = queryset.filter(gender=gender)
    if trial_booked == 'yes':
        queryset = queryset.filter(trial_booked=True)
    elif trial_booked == 'no':
        queryset = queryset.filter(trial_booked=False)
    if pipeline == 'open':
        queryset = queryset.filter(converted_to_member__isnull=True, status__is_final=False)
    elif pipeline == 'closed':
        queryset = queryset.filter(
            Q(converted_to_member__isnull=False) | Q(status__is_final=True)
        )
    elif pipeline == 'not_interested':
        queryset = queryset.filter(status__name__iexact='Not Interested')
    elif pipeline == 'call_done':
        queryset = queryset.filter(status__name__iexact='Call Done')
    elif pipeline == 'call_not_connected':
        queryset = queryset.filter(status__name__iexact='Call Not Connected')
    return queryset


@login_required
def lead_export(request):
    """Export leads to Excel — owners/developers only, OTP to owner emails."""
    from members.utils.owner_export import gate_owner_otp_file_export, is_gym_owner_exporter
    from django.core.exceptions import PermissionDenied

    if not is_gym_owner_exporter(request.user):
        raise PermissionDenied('Only gym owners can export enquiry data.')
    gated = gate_owner_otp_file_export(request)
    if gated is not None:
        return gated

    from openpyxl import Workbook
    from django.http import HttpResponse
    
    # Get filtered leads
    leads = Lead.objects.select_related('source', 'status', 'assigned_to').order_by('-created_at')
    leads = _apply_lead_list_filters(leads, request)
    search = (request.GET.get('search') or '').strip()
    
    # Create Excel workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Leads Export"
    
    # Headers
    headers = [
        'Lead ID', 'Name', 'Phone', 'Email', 'Source', 'Status', 
        'Priority', 'Assigned To', 'Created Date', 'Last Contacted'
    ]
    
    for col, header in enumerate(headers, 1):
        ws.cell(row=1, column=col, value=header)
    
    # Data
    for row, lead in enumerate(leads, 2):
        ws.cell(row=row, column=1, value=lead.lead_id)
        ws.cell(row=row, column=2, value=lead.full_name)
        ws.cell(row=row, column=3, value=lead.phone)
        ws.cell(row=row, column=4, value=lead.email or '')
        ws.cell(row=row, column=5, value=lead.source.name)
        ws.cell(row=row, column=6, value=lead.status.name)
        ws.cell(row=row, column=7, value=lead.get_priority_display())
        ws.cell(row=row, column=8, value=lead.assigned_to.username if lead.assigned_to else '')
        ws.cell(row=row, column=9, value=lead.created_at.strftime('%Y-%m-%d'))
        ws.cell(row=row, column=10, value=lead.last_contacted.strftime('%Y-%m-%d') if lead.last_contacted else '')
    
    # Log the export
    log_audit(
        model_name='Lead',
        object_id='export',
        action='EXPORT',
        after_data={
            'export_type': 'Excel',
            'record_count': leads.count(),
            'filters_applied': {
                'search': search,
                'status': request.GET.get('status'),
                'pipeline': request.GET.get('pipeline'),
                'assigned_to': request.GET.get('assigned_to'),
            }
        },
        user=request.user,
        request=request,
        reason='Leads exported to Excel'
    )
    
    # Log activity
    log_activity(
        user=request.user,
        action='Leads Exported',
        description=f'Exported {leads.count()} leads to Excel file',
        request=request
    )
    
    # Create response
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="leads_export.xlsx"'
    
    wb.save(response)
    return response


def _parse_followup_date(raw: str):
    """Accept yyyy-mm-dd (HTML date) or dd/mm/yyyy (GymOWl)."""
    raw = (raw or '').strip()
    if not raw:
        return None
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _followup_queue_filters(request):
    allocate_raw = (request.GET.get('allocate_to_me') or '').strip().lower()
    allocate_to_me = allocate_raw in ('1', 'true', 'yes', 'allocate_to_me', 'me')
    follow_type = (request.GET.get('follow_type') or '').strip()
    convertibility = (request.GET.get('convertibility') or '').strip()
    status = (request.GET.get('status') or '').strip()
    assigned_to = (request.GET.get('assigned_to') or '').strip()
    search = (request.GET.get('search') or request.GET.get('q') or '').strip()
    date_on = _parse_followup_date(request.GET.get('date') or '')
    try:
        per_page = max(5, min(int(request.GET.get('per_page') or '5'), 100))
    except ValueError:
        per_page = 5
    return {
        'allocate_to_me': allocate_to_me,
        'follow_type': follow_type,
        'convertibility': convertibility,
        'status': status,
        'assigned_to': assigned_to,
        'search': search,
        'date_on': date_on,
        'per_page': per_page,
    }


@login_required
def follow_up_queue(request):
    """Unified Follow Up queue (GymOWl flat list + filters)."""
    require_lead_permission(request.user, 'view')
    from crm.services.followup_queue import (
        GYMOWL_FOLLOW_TYPES,
        GYMOWL_STATUS,
        build_followup_rows,
    )

    filters = _followup_queue_filters(request)
    session = request.session
    rows = build_followup_rows(
        user=request.user,
        allocate_to_me=filters['allocate_to_me'],
        follow_type=filters['follow_type'],
        convertibility=filters['convertibility'],
        status=filters['status'],
        assigned_to=filters['assigned_to'],
        search=filters['search'],
        date_on=filters['date_on'],
        dismissed_renewal=set(session.get('dash_renewal_fu_done') or []),
        dismissed_birthday=set(session.get('fu_birthday_done') or []),
        dismissed_expired=set(session.get('fu_expired_done') or []),
        dismissed_balance_due=set(session.get('fu_balance_due_done') or []),
    )
    page_obj = Paginator(rows, filters['per_page']).get_page(request.GET.get('page'))
    q = request.GET.copy()
    q.pop('page', None)
    fu_qs = q.urlencode()

    return render(
        request,
        'crm/follow_up_queue.html',
        {
            'rows': page_obj,
            'page_obj': page_obj,
            'total_count': len(rows),
            'per_page': filters['per_page'],
            'follow_types': GYMOWL_FOLLOW_TYPES,
            'status_choices': GYMOWL_STATUS,
            'assignees': assignable_users_queryset(),
            'filters': filters,
            'date_value': filters['date_on'].isoformat() if filters['date_on'] else '',
            'fu_qs': fu_qs,
            'response_form': FollowUpResponseForm(),
        },
    )


@login_required
def follow_up_export(request):
    """Generate XLS Report for Follow Up queue — owners/developers + owner OTP."""
    from members.utils.owner_export import gate_owner_otp_file_export, is_gym_owner_exporter
    from django.core.exceptions import PermissionDenied

    if not is_gym_owner_exporter(request.user):
        raise PermissionDenied('Only gym owners can export follow-up data.')
    gated = gate_owner_otp_file_export(request)
    if gated is not None:
        return gated

    from openpyxl import Workbook
    from crm.services.followup_queue import build_followup_rows

    filters = _followup_queue_filters(request)
    session = request.session
    rows = build_followup_rows(
        user=request.user,
        allocate_to_me=filters['allocate_to_me'],
        follow_type=filters['follow_type'],
        convertibility=filters['convertibility'],
        status=filters['status'],
        assigned_to=filters['assigned_to'],
        search=filters['search'],
        date_on=filters['date_on'],
        dismissed_renewal=set(session.get('dash_renewal_fu_done') or []),
        dismissed_birthday=set(session.get('fu_birthday_done') or []),
        dismissed_expired=set(session.get('fu_expired_done') or []),
        dismissed_balance_due=set(session.get('fu_balance_due_done') or []),
    )

    wb = Workbook()
    ws = wb.active
    ws.title = 'Follow Ups'
    headers = [
        'Follow Up Date & Time', 'Status', 'Follow Up Type', 'Name', 'Number',
        'Allocate', 'Scheduled By', 'Convertibility Status', 'Comment',
    ]
    for col, h in enumerate(headers, 1):
        ws.cell(row=1, column=col, value=h)
    for i, row in enumerate(rows, 2):
        when = row.get('when')
        when_s = when.strftime('%d-%m-%Y %I:%M %p') if when else ''
        ws.cell(row=i, column=1, value=when_s)
        ws.cell(row=i, column=2, value=row.get('status_label') or '')
        ws.cell(row=i, column=3, value=row.get('follow_up_type') or '')
        ws.cell(row=i, column=4, value=row.get('name') or '')
        ws.cell(row=i, column=5, value=row.get('phone') or '')
        ws.cell(row=i, column=6, value=row.get('allocate') or '')
        ws.cell(row=i, column=7, value=row.get('scheduled_by') or '')
        ws.cell(row=i, column=8, value=row.get('convertibility_display') or row.get('convertibility') or '')
        ws.cell(row=i, column=9, value=row.get('comment') or '')

    log_audit(
        model_name='LeadFollowUp',
        object_id='export',
        action='EXPORT',
        after_data={'export_type': 'Excel', 'record_count': len(rows)},
        user=request.user,
        request=request,
        reason='Follow-ups exported to Excel',
    )
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = 'attachment; filename="follow_ups_export.xlsx"'
    wb.save(response)
    return response


@login_required
def follow_up_history(request, follow_up_id):
    """JSON history for Follow Up modal (same-page, GymOWl History tab)."""
    require_lead_permission(request.user, 'view')
    follow_up = get_object_or_404(
        LeadFollowUp.objects.select_related('lead'),
        pk=follow_up_id,
    )
    items = []
    for ix in follow_up.lead.interactions.order_by('-created_at')[:20]:
        items.append({
            'when': ix.created_at.strftime('%d-%m-%Y %H:%M'),
            'type': ix.get_interaction_type_display(),
            'subject': ix.subject or '',
            'description': ix.description or '',
            'outcome': ix.outcome or '',
            'by': ix.created_by.get_full_name() or ix.created_by.username,
        })
    # Also surface prior follow-up notes as history rows
    for fu in follow_up.lead.follow_ups.exclude(pk=follow_up.pk).order_by('-scheduled_date')[:10]:
        if not (fu.notes or '').strip():
            continue
        items.append({
            'when': (fu.completed_at or fu.scheduled_date).strftime('%d-%m-%Y %H:%M'),
            'type': 'Follow Up',
            'subject': fu.get_convertibility_display() if fu.convertibility else '',
            'description': fu.notes,
            'outcome': 'Done' if fu.completed else 'Pending',
            'by': fu.created_by.get_full_name() or fu.created_by.username if fu.created_by_id else '',
        })
    return JsonResponse({
        'lead': follow_up.lead.full_name,
        'follow_up_id': follow_up.pk,
        'items': items,
    })


@login_required
def lead_edit_modal(request, pk):
    """
    Same-page Edit Enquiry (GymOWl stays on /enquiry/list).
    GET → HTML form fragment; POST → save and redirect back to next/list.
    """
    require_lead_permission(request.user, 'change')
    lead = get_object_or_404(Lead.objects, pk=pk)
    next_url = (request.POST.get('next') or request.GET.get('next') or reverse('crm:lead_list')).strip()
    if not next_url.startswith('/'):
        next_url = reverse('crm:lead_list')

    if request.method == 'POST':
        form = LeadForm(request.POST, instance=lead)
        if form.is_valid():
            form.save()
            messages.success(request, f'Enquiry for {lead.full_name} updated.')
            return redirect(next_url)
        from members.utils.client_messages import flash_form_errors
        flash_form_errors(request, form)
        return redirect(next_url)

    form = LeadForm(instance=lead)
    return render(request, 'crm/_lead_edit_modal_body.html', {
        'form': form,
        'lead': lead,
        'next': next_url,
    })


@login_required
@require_POST
def follow_up_response(request, follow_up_id):
    """Save GymOWl-style follow-up response (+ optional mark done)."""
    require_lead_permission(request.user, 'followup_response')
    follow_up = get_object_or_404(LeadFollowUp, pk=follow_up_id)
    form = FollowUpResponseForm(request.POST)
    next_url = (request.POST.get('next') or '').strip()
    if not form.is_valid():
        from members.utils.client_messages import flash_form_errors
        flash_form_errors(request, form)
        if next_url.startswith('/'):
            return redirect(next_url)
        return redirect('crm:follow_up_queue')

    data = form.cleaned_data
    follow_up.convertibility = data['convertibility']
    note_bits = [data['customer_response'].strip(), data['customer_remarks'].strip()]
    follow_up.notes = ' | '.join(b for b in note_bits if b)
    follow_up.save(update_fields=['convertibility', 'notes'])

    LeadInteraction.objects.create(
        lead=follow_up.lead,
        interaction_type='FOLLOW_UP',
        subject=data['customer_response'][:200],
        description=data['customer_remarks'],
        outcome=data['convertibility'],
        created_by=request.user,
    )
    follow_up.lead.last_contacted = timezone.now()
    follow_up.lead.score_tier = data['convertibility'] if data['convertibility'] in {
        Lead.SCORE_HOT, Lead.SCORE_WARM, Lead.SCORE_COLD
    } else follow_up.lead.score_tier
    follow_up.lead.save(update_fields=['last_contacted', 'score_tier', 'updated_at'])

    if data.get('mark_done'):
        follow_up.completed = True
        follow_up.completed_at = timezone.now()
        follow_up.completed_by = request.user
        follow_up.save(update_fields=['completed', 'completed_at', 'completed_by'])
        messages.success(request, 'Response saved and follow-up marked done.')
    else:
        messages.success(request, 'Follow-up response saved.')

    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('crm:follow_up_queue')


def _synthetic_history_key(kind: str, member_id: int) -> str:
    return f'{kind}:{member_id}'


def _mark_synthetic_done(session, kind: str, member_id: int) -> bool:
    key_map = {
        'renewal': 'dash_renewal_fu_done',
        'birthday': 'fu_birthday_done',
        'expired': 'fu_expired_done',
        'balance_due': 'fu_balance_due_done',
    }
    session_key = key_map.get(kind)
    if not session_key or not member_id:
        return False
    done = list(session.get(session_key) or [])
    if member_id not in done:
        done.append(member_id)
        session[session_key] = done
        session.modified = True
    return True


@login_required
@require_POST
def dismiss_synthetic_followup(request):
    """Mark birthday / renewal / expired queue rows done (session)."""
    require_lead_permission(request.user, 'change')
    kind = (request.POST.get('kind') or '').strip()
    try:
        member_id = int(request.POST.get('member_id') or 0)
    except (TypeError, ValueError):
        member_id = 0
    if _mark_synthetic_done(request.session, kind, member_id):
        messages.success(request, 'Follow-up marked done.')
    else:
        messages.error(request, 'Could not mark that follow-up done.')
    next_url = (request.POST.get('next') or '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('crm:follow_up_queue')


@login_required
@require_POST
def synthetic_follow_up_response(request):
    """GymOWl Edit Response for renewal / birthday / expired queue rows."""
    require_lead_permission(request.user, 'change')
    form = FollowUpResponseForm(request.POST)
    kind = (request.POST.get('kind') or '').strip()
    try:
        member_id = int(request.POST.get('member_id') or 0)
    except (TypeError, ValueError):
        member_id = 0
    next_url = (request.POST.get('next') or '').strip()
    if kind not in ('renewal', 'birthday', 'expired') or not member_id:
        messages.error(request, 'Could not save that follow-up response.')
        return redirect(next_url if next_url.startswith('/') else 'crm:follow_up_queue')
    if not form.is_valid():
        from members.utils.client_messages import flash_form_errors
        flash_form_errors(request, form)
        return redirect(next_url if next_url.startswith('/') else 'crm:follow_up_queue')

    data = form.cleaned_data
    hist = dict(request.session.get('fu_synthetic_history') or {})
    key = _synthetic_history_key(kind, member_id)
    items = list(hist.get(key) or [])
    items.insert(0, {
        'when': timezone.localtime().strftime('%d-%m-%Y %H:%M'),
        'type': 'Follow Up',
        'subject': data['customer_response'][:200],
        'description': data['customer_remarks'],
        'outcome': data['convertibility'],
        'by': request.user.get_full_name() or request.user.username,
    })
    hist[key] = items[:50]
    request.session['fu_synthetic_history'] = hist
    request.session.modified = True

    # Persist per member so the response survives logout and shows on the profile.
    from members.models import MemberFollowUp
    member_obj = Member.objects.filter(pk=member_id).first()
    if member_obj is not None:
        now = timezone.now()
        done = bool(data.get('mark_done'))
        MemberFollowUp.objects.create(
            member=member_obj,
            kind=kind,
            scheduled_on=now,
            status=MemberFollowUp.STATUS_DONE if done else MemberFollowUp.STATUS_PENDING,
            response=(data['customer_response'] or '')[:200],
            remarks=data['customer_remarks'] or '',
            convertibility=data.get('convertibility') or '',
            created_by=request.user,
            completed_at=now if done else None,
        )

    if data.get('mark_done'):
        _mark_synthetic_done(request.session, kind, member_id)
        messages.success(request, 'Response saved and follow-up marked done.')
    else:
        messages.success(request, 'Follow-up response saved.')

    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('crm:follow_up_queue')


@login_required
def synthetic_follow_up_history(request):
    """JSON history for synthetic Follow Up modal History tab."""
    require_lead_permission(request.user, 'view')
    kind = (request.GET.get('kind') or '').strip()
    try:
        member_id = int(request.GET.get('member_id') or 0)
    except (TypeError, ValueError):
        member_id = 0
    hist = dict(request.session.get('fu_synthetic_history') or {})
    items = list(hist.get(_synthetic_history_key(kind, member_id)) or [])
    member_name = ''
    if member_id:
        m = Member.objects.filter(pk=member_id).only('name').first()
        member_name = m.name if m else ''
    return JsonResponse({
        'kind': kind,
        'member_id': member_id,
        'lead': member_name,
        'items': items,
    })


@login_required
@require_POST
def bulk_assign_leads(request):
    """Assign multiple enquiries to one staff user."""
    require_lead_permission(request.user, 'bulk_assign')
    raw_ids = request.POST.getlist('lead_ids')
    assignee_id = (request.POST.get('assigned_to') or '').strip()
    next_url = (request.POST.get('next') or reverse('crm:lead_list')).strip()
    if not next_url.startswith('/'):
        next_url = reverse('crm:lead_list')
    if not raw_ids or not assignee_id.isdigit():
        messages.error(request, 'Select enquiries and a staff member to assign.')
        return redirect(next_url)
    assignee = get_object_or_404(User, pk=int(assignee_id))
    if assignee not in list(assignable_users_queryset()) and not request.user.is_superuser:
        # still allow if assignee is active staff in queryset
        if not assignable_users_queryset().filter(pk=assignee.pk).exists():
            messages.error(request, 'That user cannot be assigned enquiries.')
            return redirect(next_url)
    updated = 0
    for lid in raw_ids:
        if not str(lid).isdigit():
            continue
        lead = Lead.objects.filter(pk=int(lid)).first()
        if not lead:
            continue
        lead.assigned_to = assignee
        lead.save(update_fields=['assigned_to', 'updated_at'])
        try:
            notify_lead_assigned(lead, assignee)
        except Exception:
            pass
        updated += 1
    messages.success(request, f'Assigned {updated} enquir{"y" if updated == 1 else "ies"} to {assignee.get_full_name() or assignee.username}.')
    return redirect(next_url)


@login_required
def inquiry_intake(request):
    """Fast walk-in / phone inquiry capture."""
    require_lead_permission(request.user, 'add')
    from .forms import InquiryIntakeForm

    if request.method == 'POST':
        form = InquiryIntakeForm(request.POST)
        if form.is_valid():
            lead = form.save()
            messages.success(
                request,
                f'Inquiry saved for {lead.full_name} ({lead.lead_id}) — interest: {lead.get_score_tier_display()}.',
            )
            return redirect('crm:lead_detail', pk=lead.pk)
        from members.utils.client_messages import flash_form_errors

        flash_form_errors(request, form)
    else:
        form = InquiryIntakeForm()

    return render(request, 'crm/inquiry_intake.html', {'form': form})


def _sync_lead_trial_flags_from_booking(lead: Lead, slot: TrialSlot) -> None:
    """Mark enquiry as trial-booked using the slot date window (prospect-only)."""
    lead.trial_booked = True
    lead.trial_start_date = slot.slot_date
    lead.trial_end_date = slot.slot_date
    lead.save(
        update_fields=[
            'trial_booked',
            'trial_start_date',
            'trial_end_date',
            'updated_at',
        ]
    )


@login_required
def trial_management(request):
    """Business Setting hub: CRM leads with trial booked (GymOWl Trial Management nav parity)."""
    require_lead_permission(request.user, 'view')

    qs = Lead.objects.filter(trial_booked=True).select_related(
        'source', 'status', 'assigned_to',
    )

    search = (request.GET.get('q') or request.GET.get('search') or '').strip()
    confirmation = (request.GET.get('confirmation') or 'all').strip().lower()
    assigned_to = (request.GET.get('assigned_to') or '').strip()

    if search:
        qs = qs.filter(
            Q(first_name__icontains=search)
            | Q(last_name__icontains=search)
            | Q(phone__icontains=search)
            | Q(email__icontains=search)
            | Q(lead_id__icontains=search)
        )
    if confirmation == 'pending':
        qs = qs.filter(trial_confirmed=False)
    elif confirmation == 'confirmed':
        qs = qs.filter(trial_confirmed=True)
    if assigned_to.isdigit():
        qs = qs.filter(assigned_to_id=int(assigned_to))

    qs = qs.order_by('-updated_at', '-created_at')

    booked_total = Lead.objects.filter(trial_booked=True).count()
    confirmed_total = Lead.objects.filter(trial_booked=True, trial_confirmed=True).count()
    pending_total = booked_total - confirmed_total

    page_obj = Paginator(qs, 25).get_page(request.GET.get('page'))
    can_change = has_model_permission(request.user, 'Lead', 'change')

    has_filters = bool(search) or confirmation != 'all' or bool(assigned_to)

    upcoming_slots = (
        TrialSlot.objects.filter(is_active=True, slot_date__gte=date.today())
        .annotate(
            active_bookings=Count(
                'bookings',
                filter=Q(
                    bookings__status__in=[
                        TrialBooking.STATUS_BOOKED,
                        TrialBooking.STATUS_ATTENDED,
                    ]
                ),
            )
        )
        .order_by('slot_date', 'start_time')[:8]
    )

    return render(
        request,
        'crm/trial_management.html',
        {
            'page_obj': page_obj,
            'leads': page_obj.object_list,
            'search': search,
            'confirmation': confirmation,
            'assigned_to': assigned_to,
            'assignees': assignable_users_queryset(),
            'booked_total': booked_total,
            'pending_total': pending_total,
            'confirmed_total': confirmed_total,
            'can_change': can_change,
            'has_filters': has_filters,
            'upcoming_slots': upcoming_slots,
            'slot_total': TrialSlot.objects.filter(is_active=True).count(),
        },
    )


@login_required
@require_POST
def trial_confirm(request, pk):
    """Toggle trial_confirmed for a booked trial lead (prospect enquiry — not a member)."""
    require_lead_permission(request.user, 'change')
    lead = get_object_or_404(Lead.objects, pk=pk, trial_booked=True)
    action = (request.POST.get('action') or 'confirm').strip().lower()
    before = {'trial_confirmed': lead.trial_confirmed}
    if action == 'unconfirm':
        lead.trial_confirmed = False
        msg = f'Trial for {lead.full_name} marked as still pending confirmation.'
    else:
        lead.trial_confirmed = True
        msg = f'Trial confirmed for {lead.full_name}.'
    lead.save(update_fields=['trial_confirmed', 'updated_at'])
    log_audit(
        model_name='Lead',
        object_id=lead.pk,
        action='UPDATE',
        before_data=before,
        after_data={'trial_confirmed': lead.trial_confirmed},
        user=request.user,
        request=request,
        reason='Trial confirmation from Trial Management hub',
    )
    messages.success(request, msg)
    next_url = (request.POST.get('next') or '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('crm:trial_management')


@login_required
def trial_slot_calendar(request):
    """Week/day agenda of prospect trial slots."""
    require_lead_permission(request.user, 'view')

    try:
        anchor = date.fromisoformat((request.GET.get('week') or '').strip())
    except ValueError:
        anchor = date.today()
    week_start = anchor - timedelta(days=anchor.weekday())  # Monday
    week_end = week_start + timedelta(days=6)
    day_raw = (request.GET.get('day') or '').strip()
    try:
        focus_day = date.fromisoformat(day_raw) if day_raw else date.today()
    except ValueError:
        focus_day = date.today()
    if focus_day < week_start or focus_day > week_end:
        focus_day = week_start

    show = (request.GET.get('show') or 'active').strip().lower()
    qs = TrialSlot.objects.select_related('trainer').annotate(
        active_bookings=Count(
            'bookings',
            filter=Q(
                bookings__status__in=[
                    TrialBooking.STATUS_BOOKED,
                    TrialBooking.STATUS_ATTENDED,
                ]
            ),
        )
    )
    if show == 'active':
        qs = qs.filter(is_active=True)
    elif show == 'inactive':
        qs = qs.filter(is_active=False)

    week_slots = list(
        qs.filter(slot_date__gte=week_start, slot_date__lte=week_end).order_by(
            'slot_date', 'start_time'
        )
    )
    day_slots = [s for s in week_slots if s.slot_date == focus_day]

    days = []
    for i in range(7):
        d = week_start + timedelta(days=i)
        days.append(
            {
                'date': d,
                'slots': [s for s in week_slots if s.slot_date == d],
                'is_focus': d == focus_day,
                'is_today': d == date.today(),
            }
        )

    can_change = has_model_permission(request.user, 'Lead', 'change')
    return render(
        request,
        'crm/trial_slot_calendar.html',
        {
            'week_start': week_start,
            'week_end': week_end,
            'prev_week': (week_start - timedelta(days=7)).isoformat(),
            'next_week': (week_start + timedelta(days=7)).isoformat(),
            'focus_day': focus_day,
            'days': days,
            'day_slots': day_slots,
            'show': show,
            'can_change': can_change,
            'slot_count_week': len(week_slots),
        },
    )


@login_required
def trial_slot_add(request):
    """Create prospect trial slot(s) across a date range."""
    require_lead_permission(request.user, 'change')
    if request.method == 'POST':
        form = TrialSlotCreateForm(request.POST)
        if form.is_valid():
            created = form.create_slots()
            n = len(created)
            messages.success(
                request,
                f'Created {n} free-trial time slot{"s" if n != 1 else ""}.',
            )
            return redirect('crm:trial_slot_calendar')
        from members.utils.client_messages import flash_form_errors

        flash_form_errors(request, form)
    else:
        tomorrow = date.today() + timedelta(days=1)
        form = TrialSlotCreateForm(
            initial={
                'start_date': tomorrow,
                'end_date': tomorrow,
                'capacity': 5,
                'interval': '60',
                'activity_type': TrialSlot.ACTIVITY_GENERAL,
            }
        )
    return render(
        request,
        'crm/trial_slot_form.html',
        {'form': form, 'title': 'Create free-trial time slots'},
    )


@login_required
def trial_slot_detail(request, pk):
    """Slot detail + book enquiry into this prospect trial."""
    require_lead_permission(request.user, 'view')
    slot = get_object_or_404(
        TrialSlot.objects.select_related('trainer'),
        pk=pk,
    )
    bookings = (
        slot.bookings.exclude(status=TrialBooking.STATUS_CANCELLED)
        .select_related('lead', 'lead__status')
        .order_by('booked_at')
    )
    can_change = has_model_permission(request.user, 'Lead', 'change')
    form = None
    if can_change and request.method == 'POST':
        form = TrialBookLeadForm(request.POST, slot=slot)
        if form.is_valid():
            lead = form.cleaned_data['lead']
            # Rebook: cancel other active bookings for this prospect on other slots
            TrialBooking.objects.filter(
                lead=lead,
            ).exclude(status=TrialBooking.STATUS_CANCELLED).exclude(slot=slot).update(
                status=TrialBooking.STATUS_CANCELLED,
            )
            booking = TrialBooking.objects.create(
                slot=slot,
                lead=lead,
                status=TrialBooking.STATUS_BOOKED,
                booked_by=request.user,
                notes=form.cleaned_data.get('notes') or '',
            )
            _sync_lead_trial_flags_from_booking(lead, slot)
            log_audit(
                model_name='TrialBooking',
                object_id=booking.pk,
                action='CREATE',
                after_data={
                    'slot_id': slot.pk,
                    'lead_id': lead.pk,
                    'status': booking.status,
                },
                user=request.user,
                request=request,
                reason='Prospect booked into trial slot',
            )
            messages.success(
                request,
                f'Booked a free trial for {lead.full_name} on {slot.slot_date}.',
            )
            return redirect('crm:trial_slot_detail', pk=slot.pk)
        from members.utils.client_messages import flash_form_errors

        flash_form_errors(request, form)
    elif can_change:
        form = TrialBookLeadForm(slot=slot)

    return render(
        request,
        'crm/trial_slot_detail.html',
        {
            'slot': slot,
            'bookings': bookings,
            'form': form,
            'can_change': can_change,
        },
    )


@login_required
@require_POST
def trial_slot_toggle(request, pk):
    """Activate / deactivate a prospect trial slot (soft; keeps bookings)."""
    require_lead_permission(request.user, 'change')
    slot = get_object_or_404(TrialSlot, pk=pk)
    active_n = slot.bookings.filter(
        status__in=[TrialBooking.STATUS_BOOKED, TrialBooking.STATUS_ATTENDED]
    ).count()
    slot.is_active = not slot.is_active
    slot.save(update_fields=['is_active', 'updated_at'])
    if slot.is_active:
        messages.success(request, 'Trial slot is open for bookings.')
    else:
        if active_n:
            messages.warning(
                request,
                f'Trial slot closed. {active_n} existing booking(s) are still listed; '
                f'new bookings are paused.',
            )
        else:
            messages.success(request, 'Trial slot closed for new bookings.')
    next_url = (request.POST.get('next') or '').strip()
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('crm:trial_slot_detail', pk=slot.pk)


@login_required
@require_POST
def trial_booking_cancel(request, pk):
    """Cancel a prospect's trial booking (frees capacity)."""
    require_lead_permission(request.user, 'change')
    booking = get_object_or_404(
        TrialBooking.objects.select_related('lead', 'slot'),
        pk=pk,
    )
    booking.status = TrialBooking.STATUS_CANCELLED
    booking.save(update_fields=['status'])
    messages.success(
        request,
        f'Trial booking cancelled for {booking.lead.full_name}.',
    )
    return redirect('crm:trial_slot_detail', pk=booking.slot_id)
