from __future__ import annotations

from datetime import datetime, timedelta
from datetime import time as dt_time

from django import forms

from members.models import Employee, Member

from .models import ClassBooking, GroupClass

INTERVAL_CHOICES = [
    ('', '— Manual end time —'),
    ('30', '30 min'),
    ('60', '1 hour'),
    ('90', '1 hour 30 min'),
    ('120', '2 hours'),
]


def _end_from_start(start: dt_time, minutes: int) -> dt_time:
    base = datetime.combine(datetime.today().date(), start) + timedelta(minutes=minutes)
    return base.time()


def iter_session_dates(start_date, end_date):
    """Inclusive daily dates from start through end."""
    if end_date < start_date:
        return
    cur = start_date
    while cur <= end_date:
        yield cur
        cur += timedelta(days=1)


class GroupClassForm(forms.ModelForm):
    """Edit single session (and shared fields for create when not using range)."""

    class Meta:
        model = GroupClass
        fields = [
            'name', 'description', 'instructor', 'session_date',
            'start_time', 'end_time', 'capacity', 'is_active',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'instructor': forms.Select(attrs={'class': 'form-select'}),
            'session_date': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'class': 'form-control', 'type': 'date'},
            ),
            'start_time': forms.TimeInput(
                format='%H:%M',
                attrs={'class': 'form-control', 'type': 'time'},
            ),
            'end_time': forms.TimeInput(
                format='%H:%M',
                attrs={'class': 'form-control', 'type': 'time'},
            ),
            'capacity': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['instructor'].queryset = Employee.objects.filter(
            is_active=True,
            job_role=Employee.JOB_TRAINER,
        ).order_by('name')
        self.fields['instructor'].required = False
        self.fields['instructor'].empty_label = '— Unassigned —'
        self.fields['session_date'].input_formats = ['%Y-%m-%d']
        self.fields['start_time'].input_formats = ['%H:%M', '%H:%M:%S']
        self.fields['end_time'].input_formats = ['%H:%M', '%H:%M:%S']


class GroupClassCreateForm(forms.Form):
    """GymOWl-shaped create: interval duration + start/end date expand to sessions."""

    name = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    description = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
    )
    instructor = forms.ModelChoiceField(
        queryset=Employee.objects.none(),
        required=False,
        empty_label='— Unassigned —',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    interval = forms.ChoiceField(
        choices=INTERVAL_CHOICES,
        required=False,
        label='Interval',
        help_text='Optional duration preset (fills end time from start).',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_interval'}),
    )
    start_time = forms.TimeField(
        widget=forms.TimeInput(attrs={'class': 'form-control', 'type': 'time', 'id': 'id_start_time'}),
    )
    end_time = forms.TimeField(
        required=False,
        widget=forms.TimeInput(attrs={'class': 'form-control', 'type': 'time', 'id': 'id_end_time'}),
    )
    start_date = forms.DateField(
        label='Start date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    end_date = forms.DateField(
        label='End date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        help_text='Creates one class per day from start through end (inclusive).',
    )
    capacity = forms.IntegerField(
        min_value=1,
        initial=20,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
    )
    is_active = forms.BooleanField(
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['instructor'].queryset = Employee.objects.filter(
            is_active=True,
            job_role=Employee.JOB_TRAINER,
        ).order_by('name')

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
                end_t = _end_from_start(start_t, mins)
                cleaned['end_time'] = end_t

        if start_t and end_t and end_t <= start_t:
            self.add_error('end_time', 'End time must be after start time.')

        if not end_t:
            self.add_error('end_time', 'Enter an end time or choose an interval.')

        if start_d and end_d and end_d < start_d:
            self.add_error('end_date', 'End date must be on or after start date.')

        if start_d and end_d and (end_d - start_d).days > 90:
            self.add_error('end_date', 'Date range cannot exceed 90 days.')

        return cleaned

    def create_sessions(self) -> list[GroupClass]:
        cleaned = self.cleaned_data
        created: list[GroupClass] = []
        for session_date in iter_session_dates(cleaned['start_date'], cleaned['end_date']):
            obj = GroupClass(
                name=cleaned['name'],
                description=cleaned.get('description') or '',
                instructor=cleaned.get('instructor'),
                session_date=session_date,
                start_time=cleaned['start_time'],
                end_time=cleaned['end_time'],
                capacity=cleaned['capacity'],
                is_active=bool(cleaned.get('is_active')),
            )
            obj.full_clean()
            obj.save()
            created.append(obj)
        return created


class ClassBookingForm(forms.Form):
    member = forms.ModelChoiceField(
        queryset=Member.objects.none(),
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Member',
    )
    notes = forms.CharField(
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Optional note',
        }),
    )

    def __init__(self, *args, group_class: GroupClass | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.group_class = group_class
        self.fields['member'].queryset = Member.objects.order_by('name')
        self._resolved_status = ClassBooking.STATUS_BOOKED

    def clean(self):
        cleaned = super().clean()
        member = cleaned.get('member')
        if not self.group_class or not member:
            return cleaned

        if self.group_class.is_past:
            raise forms.ValidationError('Cannot book a past class.')
        if not self.group_class.is_active:
            raise forms.ValidationError('This class is deactivated.')

        active = ClassBooking.objects.filter(
            group_class=self.group_class,
            member=member,
        ).exclude(status=ClassBooking.STATUS_CANCELLED)
        if active.exists():
            self.add_error('member', 'This member already has a booking for this class.')
            return cleaned

        if self.group_class.is_full:
            self._resolved_status = ClassBooking.STATUS_WAITLIST
        else:
            self._resolved_status = ClassBooking.STATUS_BOOKED
        return cleaned
