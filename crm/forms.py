from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import date, timedelta
from .models import (
    Lead, LeadInteraction, LeadTask, LeadFollowUp, 
    CRMNote, LeadSource, LeadStatus, CRMSettings
)
from .user_choices import assignable_users_queryset


class LeadForm(forms.ModelForm):
    """Form for creating and editing leads"""
    
    class Meta:
        model = Lead
        fields = [
            'first_name', 'last_name', 'email', 'phone', 'alternate_phone',
            'gender', 'age', 'address', 'city', 'pincode', 'source', 'status',
            'priority', 'assigned_to', 'interested_in', 'budget_range',
            'preferred_time', 'notes'
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter first name'
            }),
            'last_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter last name'
            }),
            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter email address'
            }),
            'phone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter 10-digit phone number',
                'pattern': '[0-9]{10}',
                'title': 'Please enter exactly 10 digits'
            }),
            'alternate_phone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter alternate phone (optional)'
            }),
            'gender': forms.Select(attrs={'class': 'form-select'}),
            'age': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '1',
                'max': '120'
            }),
            'address': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Enter full address'
            }),
            'city': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter city'
            }),
            'pincode': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Enter pincode'
            }),
            'source': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'priority': forms.Select(attrs={'class': 'form-select'}),
            'assigned_to': forms.Select(attrs={'class': 'form-select'}),
            'interested_in': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'What are they interested in?'
            }),
            'budget_range': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., ₹2000-5000/month'
            }),
            'preferred_time': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Morning 6-8 AM'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Additional notes about the lead'
            }),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from crm.bootstrap import ensure_crm_defaults
        ensure_crm_defaults()

        self.fields['source'].queryset = LeadSource.objects.filter(is_active=True).order_by('name')
        self.fields['status'].queryset = LeadStatus.objects.all().order_by('order', 'name')
        self.fields['assigned_to'].queryset = assignable_users_queryset()
        self.fields['assigned_to'].required = False
        self.fields['assigned_to'].empty_label = '---------'

        # Set default values
        if not self.instance.pk:
            settings = CRMSettings.get_settings()
            if settings.default_lead_source:
                self.fields['source'].initial = settings.default_lead_source
            if settings.default_lead_status:
                self.fields['status'].initial = settings.default_lead_status
        
        # Make phone required
        self.fields['phone'].required = True
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True
    
    def clean_phone(self):
        phone = self.cleaned_data.get('phone')
        if phone:
            # Remove any non-digit characters
            phone = ''.join(filter(str.isdigit, phone))
            if len(phone) != 10:
                raise forms.ValidationError('Phone number must be exactly 10 digits.')
        return phone
    
    def clean_alternate_phone(self):
        phone = self.cleaned_data.get('alternate_phone')
        if phone:
            # Remove any non-digit characters
            phone = ''.join(filter(str.isdigit, phone))
            if len(phone) != 10:
                raise forms.ValidationError('Alternate phone number must be exactly 10 digits.')
        return phone


class LeadInteractionForm(forms.ModelForm):
    """Form for recording lead interactions"""
    
    class Meta:
        model = LeadInteraction
        fields = [
            'interaction_type', 'subject', 'description', 'outcome', 
            'next_action', 'next_action_date'
        ]
        widgets = {
            'interaction_type': forms.Select(attrs={'class': 'form-select'}),
            'subject': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Brief subject of the interaction'
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Detailed description of the interaction'
            }),
            'outcome': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'What was the outcome?'
            }),
            'next_action': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'What should be the next action?'
            }),
            'next_action_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date'
            }),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set default next action date to 3 days from now
        if not self.instance.pk:
            default_date = timezone.now().date() + timedelta(days=3)
            self.fields['next_action_date'].initial = default_date


class LeadTaskForm(forms.ModelForm):
    """Form for creating and editing lead tasks"""
    
    class Meta:
        model = LeadTask
        fields = [
            'title', 'description', 'priority', 'status', 'assigned_to', 'due_date'
        ]
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Task title'
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Task description'
            }),
            'priority': forms.Select(attrs={'class': 'form-select'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
            'assigned_to': forms.Select(attrs={'class': 'form-select'}),
            'due_date': forms.DateTimeInput(attrs={
                'class': 'form-control',
                'type': 'datetime-local'
            }),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_to'].queryset = assignable_users_queryset()
        # Set default due date to tomorrow
        if not self.instance.pk:
            default_datetime = timezone.now() + timedelta(days=1)
            self.fields['due_date'].initial = default_datetime


class LeadFollowUpForm(forms.ModelForm):
    """Form for scheduling lead follow-ups"""
    
    class Meta:
        model = LeadFollowUp
        fields = ['scheduled_date', 'notes']
        widgets = {
            'scheduled_date': forms.DateTimeInput(attrs={
                'class': 'form-control',
                'type': 'datetime-local'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Notes for the follow-up'
            }),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set default follow-up date
        if not self.instance.pk:
            settings = CRMSettings.get_settings()
            default_datetime = timezone.now() + timedelta(days=settings.default_follow_up_days)
            self.fields['scheduled_date'].initial = default_datetime


class CRMNoteForm(forms.ModelForm):
    """Form for creating CRM notes"""
    
    class Meta:
        model = CRMNote
        fields = ['title', 'content', 'lead']
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Note title'
            }),
            'content': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 5,
                'placeholder': 'Note content'
            }),
            'lead': forms.Select(attrs={'class': 'form-select'})
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make lead optional
        self.fields['lead'].required = False


class InquiryIntakeForm(forms.ModelForm):
    """Minimal walk-in / phone inquiry capture."""

    class Meta:
        model = Lead
        fields = [
            'first_name', 'last_name', 'phone', 'email',
            'source', 'priority', 'interested_in', 'notes',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last name'}),
            'phone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '10-digit mobile',
                'pattern': '[0-9]{10}',
            }),
            'email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Email (optional)'}),
            'source': forms.Select(attrs={'class': 'form-select'}),
            'priority': forms.Select(attrs={'class': 'form-select'}),
            'interested_in': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Interested in (e.g. Gym, PT, Zumba)',
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Quick notes from the inquiry',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from crm.bootstrap import ensure_crm_defaults
        ensure_crm_defaults()
        settings = CRMSettings.get_settings()
        self.fields['source'].queryset = LeadSource.objects.filter(is_active=True).order_by('name')
        self.fields['phone'].required = True
        self.fields['first_name'].required = True
        self.fields['last_name'].required = True
        if settings.default_lead_source_id:
            self.fields['source'].initial = settings.default_lead_source_id
        self.fields['priority'].initial = 'MEDIUM'

    def clean_phone(self):
        phone = self.cleaned_data.get('phone') or ''
        phone = ''.join(filter(str.isdigit, phone))
        if len(phone) != 10:
            raise forms.ValidationError('Phone number must be exactly 10 digits.')
        return phone

    def save(self, commit=True):
        lead = super().save(commit=False)
        settings = CRMSettings.get_settings()
        if not lead.status_id and settings.default_lead_status_id:
            lead.status = settings.default_lead_status
        if not lead.status_id:
            lead.status = LeadStatus.objects.order_by('order', 'name').first()
        if commit:
            lead.save()
        return lead


class LeadSearchForm(forms.Form):
    """Form for searching leads"""
    search = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Search by name, phone, email, or lead ID...'
        })
    )
    status = forms.ModelChoiceField(
        queryset=LeadStatus.objects.all(),
        required=False,
        empty_label="All Statuses",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    source = forms.ModelChoiceField(
        queryset=LeadSource.objects.filter(is_active=True),
        required=False,
        empty_label="All Sources",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    priority = forms.ChoiceField(
        choices=[('', 'All Priorities')] + Lead.PRIORITY_CHOICES,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    score_tier = forms.ChoiceField(
        choices=[('', 'All Scores')] + Lead.SCORE_TIER_CHOICES,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    assigned_to = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        empty_label="All Users",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    date_from = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'class': 'form-control',
            'type': 'date'
        })
    )
    date_to = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={
            'class': 'form-control',
            'type': 'date'
        })
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from crm.bootstrap import ensure_crm_defaults
        ensure_crm_defaults()
        self.fields['status'].queryset = LeadStatus.objects.all().order_by('order', 'name')
        self.fields['source'].queryset = LeadSource.objects.filter(is_active=True).order_by('name')
        self.fields['assigned_to'].queryset = assignable_users_queryset()


class LeadConversionForm(forms.Form):
    """Form for converting leads to members"""
    member_name = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Member name'
        })
    )
    member_phone = forms.CharField(
        max_length=15,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Member phone number'
        })
    )
    member_email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'Member email (optional)'
        })
    )
    conversion_value = forms.DecimalField(
        max_digits=10,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'placeholder': 'Conversion value (optional)'
        })
    )
    conversion_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Conversion notes (optional)'
        })
    )
    
    def clean_member_phone(self):
        phone = self.cleaned_data.get('member_phone')
        if phone:
            # Remove any non-digit characters
            phone = ''.join(filter(str.isdigit, phone))
            if len(phone) != 10:
                raise forms.ValidationError('Phone number must be exactly 10 digits.')
        return phone


class CRMSettingsForm(forms.ModelForm):
    """Form for CRM settings"""
    
    class Meta:
        model = CRMSettings
        fields = [
            'default_lead_source', 'default_lead_status', 'auto_assign_leads',
            'default_follow_up_days', 'stale_lead_days', 'email_notifications',
            'task_reminders'
        ]
        widgets = {
            'default_lead_source': forms.Select(attrs={'class': 'form-select'}),
            'default_lead_status': forms.Select(attrs={'class': 'form-select'}),
            'auto_assign_leads': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'default_follow_up_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '1',
                'max': '30'
            }),
            'stale_lead_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '1',
                'max': '90'
            }),
            'email_notifications': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
            'task_reminders': forms.CheckboxInput(attrs={
                'class': 'form-check-input',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from crm.bootstrap import ensure_crm_defaults
        ensure_crm_defaults()
        self.fields['default_lead_source'].queryset = LeadSource.objects.filter(is_active=True).order_by('name')
        self.fields['default_lead_status'].queryset = LeadStatus.objects.all().order_by('order', 'name')
        self.fields['email_notifications'].help_text = (
            'Team members get emails when leads or tasks are assigned to them. '
            'New leads with an email address get a short thank-you from the gym.'
        )
        self.fields['task_reminders'].help_text = (
            'Once a day when someone uses the app, due and overdue tasks '
            '(and follow-ups for today) are emailed to the right people.'
        )
