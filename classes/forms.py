from django import forms

from members.models import Employee, Member

from .models import ClassBooking, GroupClass


class GroupClassForm(forms.ModelForm):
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
            'session_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'start_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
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

    def clean_member(self):
        member = self.cleaned_data['member']
        if not self.group_class:
            return member
        if self.group_class.is_full:
            raise forms.ValidationError('This class is full.')
        if ClassBooking.objects.filter(
            group_class=self.group_class,
            member=member,
            status=ClassBooking.STATUS_BOOKED,
        ).exists():
            raise forms.ValidationError('This member is already booked for this class.')
        return member
