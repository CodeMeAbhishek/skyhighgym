from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import date, datetime, timedelta
from datetime import time as dt_time

from .models import (
    Lead, LeadInteraction, LeadTask, LeadFollowUp,
    CRMNote, LeadSource, LeadStatus, CRMSettings,
    TrialSlot, TrialBooking,
)
from .user_choices import assignable_users_queryset


TRIAL_INTERVAL_CHOICES = [
    ('', '— Set end time yourself —'),
    ('30', '30 min'),
    ('60', '1 hour'),
    ('90', '1 hour 30 min'),
    ('120', '2 hours'),
]


def _trial_end_from_start(start: dt_time, minutes: int) -> dt_time:
    base = datetime.combine(datetime.today().date(), start) + timedelta(minutes=minutes)
    return base.time()


def iter_trial_slot_dates(start_date, end_date):
    if end_date < start_date:
        return
    cur = start_date
    while cur <= end_date:
        yield cur
        cur += timedelta(days=1)


class LeadForm(forms.ModelForm):
    """Form for creating and editing leads"""
    
    class Meta:
        model = Lead
        fields = [
            'first_name', 'last_name', 'email', 'phone', 'alternate_phone',
            'gender', 'age', 'address', 'city', 'pincode', 'source', 'status',
            'priority', 'assigned_to', 'interested_in', 'gym_services', 'lead_type',
            'budget_range', 'preferred_time',
            'trial_booked', 'trial_confirmed', 'trial_start_date', 'trial_end_date',
            'marital_status', 'birth_date', 'anniversary_date',
            'occupation', 'company_name',
            'emergency_contact_person', 'emergency_contact_number',
            'heard_about_us', 'currently_exercising', 'health_challenges',
            'member_referral', 'other_referral', 'personality_type',
            'notes',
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
            'gym_services': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Gym floor, personal training, group classes',
            }),
            'lead_type': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Hot, Warm, Walk-in',
            }),
            'budget_range': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., ₹2000-5000/month'
            }),
            'preferred_time': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Morning 6-8 AM'
            }),
            'trial_booked': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'trial_confirmed': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'trial_start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'trial_end_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'marital_status': forms.Select(attrs={'class': 'form-select'}),
            'birth_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'anniversary_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'occupation': forms.TextInput(attrs={'class': 'form-control'}),
            'company_name': forms.TextInput(attrs={'class': 'form-control'}),
            'emergency_contact_person': forms.TextInput(attrs={'class': 'form-control'}),
            'emergency_contact_number': forms.TextInput(attrs={'class': 'form-control'}),
            'heard_about_us': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Where did you hear about us?',
            }),
            'currently_exercising': forms.NullBooleanSelect(attrs={'class': 'form-select'}),
            'health_challenges': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'If Yes Please Describe Health Issue here...',
            }),
            'member_referral': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Select Member / Employee',
            }),
            'other_referral': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Ex : Rahul'}),
            'personality_type': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Extra notes about this enquiry'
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
        self.fields['assigned_to'].empty_label = '— Unassigned —'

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
        self.fields['gender'].required = True
        self.fields['gym_services'].required = True
        self.fields['gym_services'].label = 'Gym services'
        self.fields['lead_type'].required = True
        self.fields['lead_type'].label = 'Enquiry type'
        self.fields['trial_start_date'].required = True
        self.fields['trial_start_date'].label = 'Trial start date'
        self.fields['trial_end_date'].required = True
        self.fields['trial_end_date'].label = 'Trial end date'
        self.fields['heard_about_us'].label = 'Where did you hear about us?'
        self.fields['currently_exercising'].label = 'Are you currently exercising?'
        self.fields['health_challenges'].label = 'Any Health challenges?'
        self.fields['member_referral'].label = 'Member/Employee Referral'
        self.fields['notes'].label = 'Remarks / Summary'

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('trial_start_date')
        end = cleaned.get('trial_end_date')
        if start and end and end < start:
            self.add_error('trial_end_date', 'Trial end must be on or after trial start.')
        if start or end:
            cleaned['trial_booked'] = True
        return cleaned
    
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
        if not self.instance.pk:
            settings = CRMSettings.get_settings()
            follow_up_days = int(settings.default_follow_up_days or 3)
            default_date = timezone.now().date() + timedelta(days=follow_up_days)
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
            'due_date': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={
                    'class': 'form-control',
                    'type': 'datetime-local',
                    'step': '60',
                },
            ),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['assigned_to'].queryset = assignable_users_queryset()
        self.fields['due_date'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S']
        # Set default due date to tomorrow (minute precision for datetime-local)
        if not self.instance.pk:
            default_datetime = timezone.now() + timedelta(days=1)
            self.fields['due_date'].initial = default_datetime.replace(second=0, microsecond=0)


class FollowUpResponseForm(forms.Form):
    """GymOWl-style Edit Response on a follow-up."""
    convertibility = forms.ChoiceField(
        label='Convertibility Status',
        choices=LeadFollowUp.CONVERTIBILITY_CHOICES,
        required=True,
        widget=forms.Select(attrs={'class': 'form-select', 'required': True}),
    )
    customer_response = forms.CharField(
        label='Customer Response',
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Short outcome (e.g. Will visit tomorrow)',
            'required': True,
        }),
    )
    customer_remarks = forms.CharField(
        label='Customer Remarks',
        required=True,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Notes from the call / visit…',
            'required': True,
        }),
    )
    mark_done = forms.BooleanField(
        label='Also mark follow-up done',
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )


class LeadFollowUpForm(forms.ModelForm):
    """Form for scheduling lead follow-ups"""
    
    class Meta:
        model = LeadFollowUp
        fields = [
            'scheduled_date', 'follow_up_type', 'convertibility',
            'allocate_to', 'notes',
        ]
        widgets = {
            'scheduled_date': forms.DateTimeInput(
                format='%Y-%m-%dT%H:%M',
                attrs={
                    'class': 'form-control',
                    'type': 'datetime-local',
                    'step': '60',
                },
            ),
            'follow_up_type': forms.Select(attrs={'class': 'form-select'}),
            'convertibility': forms.Select(attrs={'class': 'form-select'}),
            'allocate_to': forms.Select(attrs={'class': 'form-select'}),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Type your Comments here...'
            }),
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['scheduled_date'].label = 'Follow Up Date'
        self.fields['scheduled_date'].required = True
        self.fields['scheduled_date'].input_formats = ['%Y-%m-%dT%H:%M', '%Y-%m-%dT%H:%M:%S']
        self.fields['follow_up_type'].label = 'Type'
        self.fields['follow_up_type'].required = True
        self.fields['convertibility'].label = 'Chance of joining'
        self.fields['convertibility'].required = True
        self.fields['notes'].label = 'Comments'
        self.fields['notes'].required = True
        self.fields['allocate_to'].label = 'Assign to'
        self.fields['allocate_to'].queryset = assignable_users_queryset()
        self.fields['allocate_to'].required = False
        self.fields['allocate_to'].empty_label = '— Unassigned —'
        # Set default follow-up date (minute precision for datetime-local + step=60)
        if not self.instance.pk:
            settings = CRMSettings.get_settings()
            default_datetime = timezone.now() + timedelta(days=settings.default_follow_up_days)
            self.fields['scheduled_date'].initial = default_datetime.replace(second=0, microsecond=0)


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
        self.fields['lead'].label = 'Enquiry'
        self.fields['lead'].empty_label = '— None —'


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
                'placeholder': 'Interested in (e.g. gym floor, personal training, Zumba)',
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
            'placeholder': 'Search by name, phone, email, or enquiry no...'
        })
    )
    status = forms.ModelChoiceField(
        queryset=LeadStatus.objects.all(),
        required=False,
        empty_label="All statuses",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    source = forms.ModelChoiceField(
        queryset=LeadSource.objects.filter(is_active=True),
        required=False,
        empty_label="All sources",
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    priority = forms.ChoiceField(
        choices=[('', 'All priorities')] + Lead.PRIORITY_CHOICES,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    score_tier = forms.ChoiceField(
        choices=[('', 'All interest levels')] + Lead.SCORE_TIER_CHOICES,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    assigned_to = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        empty_label="Anyone",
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
    gender = forms.ChoiceField(
        choices=[('', 'Select gender')] + list(Lead.GENDER_CHOICES),
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    trial_booked = forms.ChoiceField(
        choices=[
            ('', 'Trial Booked'),
            ('yes', 'Yes'),
            ('no', 'No'),
        ],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    per_page = forms.ChoiceField(
        choices=[('10', '10 / page'), ('20', '20 / page'), ('50', '50 / page')],
        required=False,
        initial='20',
        widget=forms.Select(attrs={'class': 'form-select'})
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
            'placeholder': 'Sale amount (optional)'
        })
    )
    conversion_notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Notes about joining (optional)'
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
        self.fields['default_lead_source'].label = 'Default enquiry source'
        self.fields['default_lead_status'].label = 'Default enquiry status'
        self.fields['auto_assign_leads'].label = 'Auto-assign new enquiries to staff'
        self.fields['stale_lead_days'].label = 'Quiet enquiry days'
        self.fields['email_notifications'].help_text = (
            'Staff get emails when enquiries or tasks are assigned to them. '
            'New enquiries with an email address get a short thank-you from the gym.'
        )
        self.fields['task_reminders'].help_text = (
            'Once a day when someone uses the app, due and overdue tasks '
            '(and follow-ups for today) are emailed to the right people.'
        )


class TrialSlotCreateForm(forms.Form):
    """Create one or more prospect trial slots across a date range."""

    activity_type = forms.ChoiceField(
        choices=TrialSlot.ACTIVITY_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Activity type',
    )
    interval = forms.ChoiceField(
        choices=TRIAL_INTERVAL_CHOICES,
        required=False,
        label='Duration',
        help_text='Optional shortcut — fills the end time from the start time.',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_trial_interval'}),
    )
    start_time = forms.TimeField(
        widget=forms.TimeInput(attrs={'class': 'form-control', 'type': 'time', 'id': 'id_trial_start_time'}),
    )
    end_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={'class': 'form-control', 'type': 'time', 'id': 'id_trial_end_time'}),
    )
    start_date = forms.DateField(
        label='Start date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    end_date = forms.DateField(
        label='End date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        help_text='Creates one free-trial time slot for each day in this range (including both dates).',
    )
    capacity = forms.IntegerField(
        min_value=1,
        initial=5,
        label='Max people',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
        help_text='How many prospects can book each time slot.',
    )
    trainer = forms.ModelChoiceField(
        queryset=None,
        required=False,
        empty_label='— Unassigned —',
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Trainer (optional)',
    )
    notes = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional note'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from members.models import Employee

        self.fields['trainer'].queryset = Employee.objects.filter(
            is_active=True,
        ).filter(Employee.trainer_q()).order_by('name')

    def clean(self):
        cleaned = super().clean()
        start_t = cleaned.get('start_time')
        end_t = cleaned.get('end_time')
        interval = (cleaned.get('interval') or '').strip()
        start_d = cleaned.get('start_date')
        end_d = cleaned.get('end_date')

        if start_t and interval:
            try:
                mins = int(interval)
            except (TypeError, ValueError):
                mins = 0
            if mins > 0:
                end_t = _trial_end_from_start(start_t, mins)
                cleaned['end_time'] = end_t

        if start_t and end_t and end_t <= start_t:
            self.add_error('end_time', 'End time must be after start time.')
        if not end_t:
            self.add_error('end_time', 'Enter an end time or choose a duration.')
        if start_d and end_d and end_d < start_d:
            self.add_error('end_date', 'End date must be on or after start date.')
        if start_d and end_d and (end_d - start_d).days > 90:
            self.add_error('end_date', 'Please keep the date range within 90 days.')
        return cleaned

    def create_slots(self) -> list[TrialSlot]:
        cleaned = self.cleaned_data
        created: list[TrialSlot] = []
        for slot_date in iter_trial_slot_dates(cleaned['start_date'], cleaned['end_date']):
            obj = TrialSlot(
                activity_type=cleaned['activity_type'],
                slot_date=slot_date,
                start_time=cleaned['start_time'],
                end_time=cleaned['end_time'],
                capacity=cleaned['capacity'],
                trainer=cleaned.get('trainer'),
                notes=cleaned.get('notes') or '',
                is_active=True,
            )
            obj.full_clean()
            obj.save()
            created.append(obj)
        return created


class TrialBookLeadForm(forms.Form):
    """Book an enquiry/prospect into a trial slot (never a Member)."""

    lead = forms.ModelChoiceField(
        queryset=Lead.objects.none(),
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Enquiry',
        help_text='Only open enquiries who have not joined as members yet.',
    )
    notes = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional note'}),
    )

    def __init__(self, *args, slot: TrialSlot | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.slot = slot
        # Do not slice — ModelChoiceField validation needs a real QuerySet.
        qs = (
            Lead.objects.filter(converted_to_member__isnull=True)
            .select_related('status', 'source')
            .order_by('-updated_at')
        )
        self.fields['lead'].queryset = qs
        self.fields['lead'].label_from_instance = (
            lambda obj: f'{obj.full_name} ({obj.lead_id}) — {obj.phone or "no phone"}'
        )

    def clean_lead(self):
        lead = self.cleaned_data['lead']
        if lead.converted_to_member_id:
            raise forms.ValidationError(
                'This person already joined as a member. Free trials are for people who have not joined yet.'
            )
        return lead

    def clean(self):
        cleaned = super().clean()
        lead = cleaned.get('lead')
        if not self.slot or not lead:
            return cleaned
        if not self.slot.is_active:
            raise forms.ValidationError('This trial slot is closed. Open it before booking.')
        if self.slot.is_full:
            raise forms.ValidationError(
                'This trial slot is full. Choose another time or free a seat first.'
            )
        exists = TrialBooking.objects.filter(
            slot=self.slot,
            lead=lead,
        ).exclude(status=TrialBooking.STATUS_CANCELLED).exists()
        if exists:
            raise forms.ValidationError('This person is already booked on this time slot.')
        return cleaned
