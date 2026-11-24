from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Q, Count, Avg, Sum
from django.utils import timezone
from django.http import JsonResponse, HttpResponse
from django.urls import reverse
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models.functions import TruncMonth, TruncDay
from datetime import date, timedelta
import json

from .models import (
    Lead, LeadInteraction, LeadTask, LeadFollowUp, LeadConversion,
    CRMNote, LeadSource, LeadStatus, CRMSettings
)
from .forms import (
    LeadForm, LeadInteractionForm, LeadTaskForm, LeadFollowUpForm,
    CRMNoteForm, LeadSearchForm, LeadConversionForm, CRMSettingsForm
)
from .user_choices import assignable_users_queryset
from .utils.notify import notify_lead_assigned, notify_lead_received, notify_task_assigned
from members.models import Member
from members.audit_utils import log_audit, log_activity
from .permissions import LeadPermissionMixin, require_lead_permission


class LeadListView(LoginRequiredMixin, LeadPermissionMixin, ListView):
    """List view for leads with filtering and search"""
    model = Lead
    template_name = 'crm/lead_list.html'
    context_object_name = 'leads'
    paginate_by = 20
    lead_permission = 'view'
    
    def get_queryset(self):
        queryset = Lead.objects.select_related('source', 'status', 'assigned_to').order_by('-created_at')
        
        # Apply filters
        search = self.request.GET.get('search')
        status = self.request.GET.get('status')
        source = self.request.GET.get('source')
        priority = self.request.GET.get('priority')
        score_tier = self.request.GET.get('score_tier')
        assigned_to = self.request.GET.get('assigned_to')
        date_from = self.request.GET.get('date_from')
        date_to = self.request.GET.get('date_to')
        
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
        
        return queryset
    
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['search_form'] = LeadSearchForm(self.request.GET)
        context['lead_sources'] = LeadSource.objects.filter(is_active=True)
        context['lead_statuses'] = LeadStatus.objects.all()
        context['users'] = assignable_users_queryset()
        
        # Add filter counts
        context['total_leads'] = Lead.objects.count()
        context['new_leads'] = Lead.objects.filter(status__name__icontains='new').count()
        context['converted_leads'] = Lead.objects.filter(converted_to_member__isnull=False).count()
        context['stale_leads'] = Lead.objects.filter(
            last_contacted__lt=timezone.now() - timedelta(days=7)
        ).count()
        context['hot_leads'] = Lead.objects.filter(
            score_tier=Lead.SCORE_HOT, converted_to_member__isnull=True
        ).count()
        
        return context


class LeadDetailView(LoginRequiredMixin, LeadPermissionMixin, DetailView):
    """Detail view for individual leads"""
    model = Lead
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
        
        return context


class LeadCreateView(LoginRequiredMixin, LeadPermissionMixin, CreateView):
    lead_permission = 'add'
    """Create new lead"""
    model = Lead
    form_class = LeadForm
    template_name = 'crm/lead_form.html'
    
    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f'Lead {form.instance.full_name} created successfully!')
        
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
            messages.warning(self.request, 'Lead saved, but notification email could not be sent.')
        
        return response
    
    def get_success_url(self):
        return reverse('crm:lead_detail', kwargs={'pk': self.object.pk})


class LeadUpdateView(LoginRequiredMixin, LeadPermissionMixin, UpdateView):
    lead_permission = 'change'
    """Update existing lead"""
    model = Lead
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
        messages.success(self.request, f'Lead {form.instance.full_name} updated successfully!')
        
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
            messages.warning(self.request, 'Lead updated, but assignment notification could not be sent.')
        
        return response
    
    def get_success_url(self):
        return reverse('crm:lead_detail', kwargs={'pk': self.object.pk})


class LeadDeleteView(LoginRequiredMixin, LeadPermissionMixin, DeleteView):
    lead_permission = 'delete'
    """Delete lead"""
    model = Lead
    template_name = 'crm/lead_confirm_delete.html'
    
    def get_success_url(self):
        return reverse('crm:lead_list')
    
    def delete(self, request, *args, **kwargs):
        lead = self.get_object()
        
        # Capture data before deletion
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
        
        # Log the lead deletion
        log_audit(
            model_name='Lead',
            object_id=lead.pk,
            action='DELETE',
            before_data=before_data,
            after_data=None,
            user=request.user,
            request=request,
            reason='Lead deleted via CRM'
        )
        
        # Log activity
        log_activity(
            user=request.user,
            action='Lead Deleted',
            description=f'Deleted lead: {lead.full_name} ({lead.lead_id})',
            request=request
        )
        
        messages.success(request, f'Lead {lead.full_name} deleted successfully!')
        return super().delete(request, *args, **kwargs)


@login_required
def lead_dashboard(request):
    """CRM Dashboard with analytics and overview"""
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
    
    # Stale leads (no contact for 7+ days)
    stale_leads = Lead.objects.filter(
        Q(last_contacted__lt=timezone.now() - timedelta(days=7)) |
        Q(last_contacted__isnull=True, created_at__lt=timezone.now() - timedelta(days=7))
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
    lead = get_object_or_404(Lead, pk=lead_id)
    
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
            
            messages.success(request, 'Interaction recorded successfully!')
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
    lead = get_object_or_404(Lead, pk=lead_id)
    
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
                messages.warning(request, 'Task created, but notification email could not be sent.')
            
            messages.success(request, 'Task created successfully!')
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = LeadTaskForm()
    
    return redirect('crm:lead_detail', pk=lead_id)


@login_required
def add_follow_up(request, lead_id):
    require_lead_permission(request.user, 'change')
    """Schedule follow-up for a lead"""
    lead = get_object_or_404(Lead, pk=lead_id)
    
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
            
            messages.success(request, 'Follow-up scheduled successfully!')
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = LeadFollowUpForm()
    
    return redirect('crm:lead_detail', pk=lead_id)


@login_required
def add_note(request, lead_id):
    require_lead_permission(request.user, 'change')
    """Add note to a lead"""
    lead = get_object_or_404(Lead, pk=lead_id)
    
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
            
            messages.success(request, 'Note added successfully!')
        else:
            from members.utils.client_messages import flash_form_errors
            flash_form_errors(request, form)
    else:
        form = CRMNoteForm()
    
    return redirect('crm:lead_detail', pk=lead_id)


@login_required
def convert_lead(request, lead_id):
    """Confirm conversion, then open member registration with lead pre-fill."""
    require_lead_permission(request.user, 'change')
    lead = get_object_or_404(Lead, pk=lead_id)

    if lead.converted_to_member:
        messages.info(
            request,
            f'This lead has already been converted to member '
            f'{lead.converted_to_member.name} (Reg ID: {lead.converted_to_member.reg_no})',
        )
        return redirect('crm:lead_detail', pk=lead.pk)

    if request.method == 'POST':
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

    return render(request, 'crm/convert_lead.html', {'lead': lead})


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
        
        messages.success(request, 'Task marked as completed!')
    
    return redirect('crm:lead_detail', pk=task.lead.pk)


@login_required
def complete_follow_up(request, follow_up_id):
    require_lead_permission(request.user, 'change')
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
        
        messages.success(request, 'Follow-up marked as completed!')
    
    return redirect('crm:lead_detail', pk=follow_up.lead.pk)


@login_required
def crm_settings(request):
    """CRM settings management"""
    require_lead_permission(request.user, 'manage')
    settings = CRMSettings.get_settings()
    
    if request.method == 'POST':
        form = CRMSettingsForm(request.POST, instance=settings)
        if form.is_valid():
            form.save()
            messages.success(request, 'CRM settings updated successfully!')
            return redirect('crm:settings')
    else:
        form = CRMSettingsForm(instance=settings)
    
    return render(request, 'crm/settings.html', {'form': form})


@login_required
def lead_analytics(request):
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


@login_required
def lead_export(request):
    """Export leads to Excel"""
    require_lead_permission(request.user, 'export')
    from openpyxl import Workbook
    from django.http import HttpResponse
    
    # Get filtered leads
    leads = Lead.objects.select_related('source', 'status', 'assigned_to').order_by('-created_at')
    
    # Apply filters from request
    search = request.GET.get('search')
    if search:
        leads = leads.filter(
            Q(first_name__icontains=search) |
            Q(last_name__icontains=search) |
            Q(email__icontains=search) |
            Q(phone__icontains=search)
        )
    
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


@login_required
def follow_up_queue(request):
    """Due / overdue / upcoming follow-up work queue."""
    require_lead_permission(request.user, 'view')
    now = timezone.now()
    mine = request.GET.get('mine') == '1'
    qs = (
        LeadFollowUp.objects.filter(completed=False)
        .select_related('lead', 'lead__status', 'lead__assigned_to', 'created_by')
        .order_by('scheduled_date')
    )
    if mine:
        qs = qs.filter(
            Q(lead__assigned_to=request.user) | Q(created_by=request.user)
        )

    overdue = qs.filter(scheduled_date__lt=now)
    due_today = qs.filter(
        scheduled_date__date=now.date(),
        scheduled_date__gte=now,
    )
    upcoming = qs.filter(scheduled_date__date__gt=now.date())[:50]

    return render(
        request,
        'crm/follow_up_queue.html',
        {
            'overdue': overdue,
            'due_today': due_today,
            'upcoming': upcoming,
            'mine_only': mine,
            'overdue_count': overdue.count(),
            'due_today_count': due_today.count(),
        },
    )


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
                f'Inquiry captured for {lead.full_name} ({lead.lead_id}) — score {lead.get_score_tier_display()}.',
            )
            return redirect('crm:lead_detail', pk=lead.pk)
        from members.utils.client_messages import flash_form_errors

        flash_form_errors(request, form)
    else:
        form = InquiryIntakeForm()

    return render(request, 'crm/inquiry_intake.html', {'form': form})
