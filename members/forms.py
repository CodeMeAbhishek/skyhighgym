from datetime import date

from django import forms
from .models import (
    Member,
    PaymentHistory,
    MemberMembership,
    MemberBodyProfile,
    MembershipPackage,
    Employee,
    StaffShift,
)


class ReferrerChoiceField(forms.ModelChoiceField):
    """Member picker labels: Name (Reg) - phone / email."""

    def label_from_instance(self, obj):
        phone = (obj.phone or '').strip() or '-'
        email = (obj.email or '').strip() or '-'
        return f"{obj.name} ({obj.reg_no}) - {phone} / {email}"


class MemberForm(forms.ModelForm):
    # Registration number series selection
    REG_NO_SERIES_CHOICES = [
        ('NUM', 'Numeric Series (e.g., 1, 2, 3...)'),
        ('A', 'A Series (e.g., A1, A2, A3...)'),
        ('B', 'B Series (e.g., B1, B2, B3...)'),
        ('C', 'C Series (e.g., C1, C2, C3...)'),
        ('D', 'D Series (e.g., D1, D2, D3...)'),
        ('E', 'E Series (e.g., E1, E2, E3...)'),
        ('UQ', 'UQ Series (e.g., UQ-1, UQ-2, UQ-3...)'),
    ]
    reg_no_series = forms.ChoiceField(
        label='Registration Number Series',
        choices=REG_NO_SERIES_CHOICES,
        initial='A',
        required=True,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    referred_by = ReferrerChoiceField(
        label='Referred by',
        queryset=Member.objects.none(),
        required=False,
        empty_label='--------- (optional)',
        widget=forms.Select(attrs={
            'class': 'form-select',
            'id': 'id_referred_by',
        }),
        help_text=(
            'Search by name, phone, email, or registration number. '
            'Their active GP/PP gets +1 month.'
        ),
    )
    
    # Payment fields (for initial Gym payment)
    amount = forms.DecimalField(label='Amount', max_digits=10, decimal_places=2, required=False)
    rem_amount = forms.DecimalField(label='Rem Amount', max_digits=10, decimal_places=2, required=False)
    payment_method = forms.ChoiceField(
        label='Payment Method',
        choices=[
            ('', 'Select Payment Method'),
            ('CASH', 'Cash'),
            ('CARD', 'Card'),
            ('UPI', 'UPI'),
            ('BANK_TRANSFER', 'Bank Transfer')
        ],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    transaction_id = forms.CharField(
        label='Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference'})
    )

    # Gym membership period fields (not model-backed; used to create a period)
    MEMBERSHIP_CHOICES = [
        ('1 Day', '1 Day'),
        ('Monthly', 'Monthly'),
        ('Quarterly', 'Quarterly'),
        ('Annual', 'Annual'),
        ('Custom', 'Custom'),
    ]
    PROGRAM_CHOICES = [
        ('GP', 'General Programme'),
        ('PP', 'Personal Programme'),
    ]
    program_selection = forms.ChoiceField(
        label='Program to create',
        choices=PROGRAM_CHOICES,
        initial='GP',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )
    membership_plan = forms.ChoiceField(label='Plan', choices=MEMBERSHIP_CHOICES, required=True)
    months_duration = forms.IntegerField(label='Months duration', min_value=1, required=False)
    membership_start_date = forms.DateField(label='Start date', required=True, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}))
    membership_end_date = forms.DateField(label='End date', required=False, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_membership_end_date', 'readonly': 'readonly', 'tabindex': '-1'}))

    # PP membership fields
    add_pp = forms.BooleanField(label='Add Personal Programme (PP) Membership?', required=False)
    edit_pp = forms.BooleanField(label='Edit Personal Programme (PP) Membership?', required=False)
    pp_plan = forms.ChoiceField(label='PP Plan', choices=MEMBERSHIP_CHOICES, required=False)
    pp_months_duration = forms.IntegerField(label='PP Months duration', min_value=1, required=False)
    pp_start_date = forms.DateField(label='PP Start date', required=False, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}))
    pp_end_date = forms.DateField(label='PP End date', required=False, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}))
    pp_amount = forms.DecimalField(label='PP Amount', max_digits=10, decimal_places=2, required=False)
    pp_rem_amount = forms.DecimalField(label='PP Rem Amount', max_digits=10, decimal_places=2, required=False)
    pp_payment_method = forms.ChoiceField(
        label='PP Payment Method',
        choices=[
            ('', 'Select Payment Method'),
            ('CASH', 'Cash'),
            ('CARD', 'Card'),
            ('UPI', 'UPI'),
            ('BANK_TRANSFER', 'Bank Transfer')
        ],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    pp_transaction_id = forms.CharField(
        label='PP Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference'})
    )
    # Webcam capture posts a data URL; optional clear flag on edit
    photo_data = forms.CharField(required=False, widget=forms.HiddenInput(attrs={'id': 'id_photo_data'}))
    clear_photo = forms.BooleanField(required=False, widget=forms.HiddenInput(attrs={'id': 'id_clear_photo'}))
    # Non-model field: never write ImageField via ModelForm (Cloudinary helper owns storage)
    photo = forms.ImageField(
        required=False,
        label='Member photo',
        widget=forms.FileInput(attrs={
            'class': 'form-control',
            'accept': 'image/*',
            'id': 'id_photo',
        }),
    )

    def __init__(self, *args, disable_dates=False, member_instance=None, **kwargs):
        self.request = kwargs.pop('request', None)
        super().__init__(*args, **kwargs)
        self.disable_dates = disable_dates
        self.member_instance = member_instance

        # Skyhigh Gym & Fitness: no member photo / Cloudinary
        from django.conf import settings as dj_settings
        if not getattr(dj_settings, 'MEMBER_PHOTOS_ENABLED', False):
            for field_name in ('photo', 'photo_data', 'clear_photo'):
                self.fields.pop(field_name, None)
        
        # Make name mandatory; phone is optional per request
        if 'name' in self.fields:
            self.fields['name'].required = True
        if 'phone' in self.fields:
            self.fields['phone'].required = False
        if 'aadhaar_number' in self.fields:
            self.fields['aadhaar_number'].required = False
        if 'gender' in self.fields:
            self.fields['gender'].required = False
        # When editing (instance has pk), remove/hide membership fields
        if self.instance and self.instance.pk:
            # Remove membership-related fields from the form when editing
            membership_fields = [
                'reg_no_series', 'program_selection', 'membership_plan', 'months_duration',
                'membership_start_date', 'membership_end_date',
                'amount', 'rem_amount', 'payment_method', 'transaction_id',
                'add_pp', 'edit_pp', 'pp_plan', 'pp_months_duration', 'pp_start_date', 'pp_end_date',
                'pp_amount', 'pp_rem_amount', 'pp_payment_method', 'pp_transaction_id',
                'referred_by',
            ]
            for field_name in membership_fields:
                if field_name in self.fields:
                    del self.fields[field_name]
        elif 'referred_by' in self.fields:
            self.fields['referred_by'].queryset = Member.objects.order_by('name', 'reg_no')
            self.fields['referred_by'].required = False
            self.fields['referred_by'].empty_label = '--------- (optional)'
            self.fields['referred_by'].help_text = (
                'Search by name, phone, email, or registration number. '
                'Their active GP/PP gets +1 month only if this new member\'s '
                'membership is at least 12 months (1 year).'
            )
            self.fields['referred_by'].widget.attrs.update({
                'class': 'form-select',
                'id': 'id_referred_by',
            })
            self.fields['referred_by'].label = 'Referred by'

    class Meta:
        model = Member
        fields = ['name', 'phone', 'email', 'gender', 'dob', 'aadhaar_number', 'referred_by']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'gender': forms.Select(attrs={'class': 'form-select'}),
            'dob': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'aadhaar_number': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '12-digit Aadhaar number',
                'inputmode': 'numeric',
                'maxlength': '12',
            }),
        }

    def clean_phone(self):
        from members.utils.phone import normalize_member_phone

        raw = self.cleaned_data.get('phone')
        try:
            phone = normalize_member_phone(raw)
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if phone:
            qs = Member.objects.filter(phone=phone)
            if self.instance and self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise forms.ValidationError(
                    'This phone number is already used by another member. '
                    'Phone must be unique (E.164). Device PIN is linked via DeviceUserMapping.'
                )
        return phone

    def clean_email(self):
        from members.email_verification_views import (
            member_email_otp_enabled,
            session_email_is_verified,
        )
        from members.utils.email_validation import check_email_address

        email = (self.cleaned_data.get('email') or '').strip()
        if not email:
            return email

        # Syntax only on save (MX needs DNS; offline EXE must still save members)
        result = check_email_address(email, check_deliverability=False)
        if not result.ok:
            raise forms.ValidationError(result.message or 'Enter a valid email address.')

        email = result.normalized
        otp_on = member_email_otp_enabled()
        if not otp_on:
            return email

        # Unchanged and already verified on the member record — OK
        if (
            self.instance
            and self.instance.pk
            and (self.instance.email or '').strip().lower() == email.lower()
            and self.instance.email_verified
        ):
            return email

        request = getattr(self, 'request', None)
        if request is not None and session_email_is_verified(request, email):
            return email

        raise forms.ValidationError(
            'Please confirm this email first: send the code to the member, '
            'enter it on the form, then save.'
        )

    def clean_aadhaar_number(self):
        aadhaar = self.cleaned_data.get('aadhaar_number')
        if aadhaar:
            digits = ''.join([c for c in str(aadhaar) if c.isdigit()])
            if len(digits) != 12:
                raise forms.ValidationError('Aadhaar number must be exactly 12 digits when provided.')
            return digits
        return aadhaar

    def clean(self):
        from django.utils import timezone
        cleaned_data = super().clean()
        
        # When editing (instance has pk), skip all membership validation
        # Only validate personal information fields
        if self.instance and self.instance.pk:
            # This is an edit - only validate personal info, skip membership fields
            return cleaned_data
        
        # For new members only: validate membership fields
        # Use centralized date validation from the model
        from .models import MemberMembership
        
        # Get selected program
        selected_program = cleaned_data.get('program_selection')
        
        # Validate GP membership dates
        start_date = cleaned_data.get('membership_start_date')
        end_date = cleaned_data.get('membership_end_date')
        
        if start_date and end_date:
            # Validate date range
            is_valid, error_msg = MemberMembership.validate_date_range(start_date, end_date)
            if not is_valid:
                self.add_error('membership_end_date', error_msg)
            # Validate overlap if GP is selected
            elif selected_program == 'GP':
                # Get the member instance (for new members, this will be None initially)
                member = self.member_instance if hasattr(self, 'member_instance') and self.member_instance else None
                
                if member:
                    # Get the current GP membership being edited (if any)
                    current_gp_membership = member.memberships.filter(
                        membership_type='Gym',
                        program_type='GP'
                    ).order_by('-start_date', '-end_date').first()
                    
                    exclude_period_id = current_gp_membership.pk if current_gp_membership else None
                    
                    is_valid, error_msg = MemberMembership.validate_membership_overlap(
                        member=member,
                        membership_type='Gym',
                        program_type='GP',
                        start_date=start_date,
                        end_date=end_date,
                        exclude_period_id=exclude_period_id
                    )
                    if not is_valid:
                        self.add_error('membership_end_date', error_msg)
        
        # Validate PP dates if applicable
        add_pp = cleaned_data.get('add_pp')
        renew_pp = cleaned_data.get('renew_pp')
        pp_start_date = cleaned_data.get('pp_start_date')
        pp_end_date = cleaned_data.get('pp_end_date')
        
        if (add_pp or renew_pp or selected_program == 'PP') and pp_start_date and pp_end_date:
            # Validate date range
            is_valid, error_msg = MemberMembership.validate_date_range(pp_start_date, pp_end_date)
            if not is_valid:
                self.add_error('pp_end_date', error_msg)
            # Validate overlap
            else:
                member = self.member_instance if hasattr(self, 'member_instance') and self.member_instance else None
                if member:
                    # Get the current PP membership being edited (if any)
                    current_pp_membership = member.memberships.filter(
                        membership_type='Personal Programme',
                        program_type='PP'
                    ).first()
                    
                    exclude_period_id = current_pp_membership.pk if current_pp_membership else None
                    
                    is_valid, error_msg = MemberMembership.validate_membership_overlap(
                        member=member,
                        membership_type='Personal Programme',
                        program_type='PP',
                        start_date=pp_start_date,
                        end_date=pp_end_date,
                        exclude_period_id=exclude_period_id
                    )
                    if not is_valid:
                        self.add_error('pp_end_date', error_msg)

        # Conditional required fields based on selected program (only for new members)
        if selected_program == 'GP':
            # Ensure GP fields present
            if not start_date:
                self.add_error('membership_start_date', 'Start date is required for GP.')
            if not cleaned_data.get('amount'):
                self.add_error('amount', 'Amount is required for GP.')
            if not cleaned_data.get('payment_method'):
                self.add_error('payment_method', 'Payment method is required for GP.')
        elif selected_program == 'PP':
            # Ensure PP fields present
            if not pp_start_date:
                self.add_error('pp_start_date', 'PP start date is required for PP.')
            if not pp_end_date:
                self.add_error('pp_end_date', 'PP end date is required for PP.')
            if not cleaned_data.get('pp_payment_method'):
                self.add_error('pp_payment_method', 'PP payment method is required for PP.')
            if not cleaned_data.get('pp_amount'):
                self.add_error('pp_amount', 'PP amount is required for PP.')

        return cleaned_data

class PaymentHistoryForm(forms.ModelForm):
    # Make key fields required
    payment_date = forms.DateField(
        required=True,
        label='Payment Date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'})
    )
    amount = forms.DecimalField(
        required=True,
        label='Amount',
        widget=forms.NumberInput(attrs={'class': 'form-control'})
    )
    payment_type = forms.ChoiceField(
        required=True,
        label='Payment Type',
        choices=PaymentHistory.PAYMENT_TYPE_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    
    # Optional field to link payment with a membership period (only when adding)
    period = forms.ModelChoiceField(
        queryset=MemberMembership.objects.none(),
        required=False,
        label='Link to Membership Period (Optional)',
        help_text='Select a membership period to link this payment with. This will be used when printing invoices.',
        widget=forms.Select(attrs={'class': 'form-select'}),
        empty_label='-- No membership period --'
    )
    
    def __init__(self, *args, member=None, is_adding=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member
        self.is_adding = is_adding
        
        # Only show period field when adding a new payment (not editing)
        if not is_adding:
            if 'period' in self.fields:
                del self.fields['period']
        elif member:
            # When adding, populate the period queryset with member's memberships
            # Order by most recent first
            memberships = MemberMembership.objects.filter(
                member=member
            ).order_by('-start_date', '-end_date')
            
            # Create a custom label function for better display
            def membership_label(membership):
                program_type = membership.program_type if hasattr(membership, 'program_type') else ''
                membership_type = membership.membership_type if hasattr(membership, 'membership_type') else ''
                plan = membership.plan if hasattr(membership, 'plan') else ''
                start = membership.start_date.strftime('%d-%m-%Y') if membership.start_date else 'N/A'
                end = membership.end_date.strftime('%d-%m-%Y') if membership.end_date else 'N/A'
                return f"{membership_type} ({plan}) - {start} to {end}"
            
            # Set queryset
            self.fields['period'].queryset = memberships
            
            # Override the label_from_instance method for better display
            original_label_from_instance = self.fields['period'].label_from_instance
            def label_from_instance(obj):
                return membership_label(obj)
            self.fields['period'].label_from_instance = label_from_instance
    
    class Meta:
        model = PaymentHistory
        fields = ['payment_date', 'amount', 'rem_amount', 'payment_type', 'payment_method', 'transaction_id', 'notes', 'period']
        labels = {
            'rem_amount': 'Remaining Amount',
            'payment_method': 'Payment Method',
            'transaction_id': 'Transaction ID',
            'notes': 'Notes',
        }
        widgets = {
            'rem_amount': forms.NumberInput(attrs={'class': 'form-control'}),
            'payment_method': forms.Select(attrs={'class': 'form-select'}),
            'transaction_id': forms.TextInput(attrs={'class': 'form-control'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

class RenewalForm(forms.Form):
    MEMBERSHIP_CHOICES = [
        ('1 Day', '1 Day'),
        ('Monthly', 'Monthly'),
        ('Quarterly', 'Quarterly'),
        ('Annual', 'Annual'),
        ('Custom', 'Custom'),
    ]
    PROGRAM_CHOICES = [
        ('GP', 'General Programme'),
        ('PP', 'Personal Programme'),
    ]
    
    program_selection = forms.ChoiceField(
        label='Program to process',
        choices=PROGRAM_CHOICES,
        initial='GP',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'})
    )

    renew_gp = forms.BooleanField(
        label='Renew Gym Membership',
        required=False,
        initial=True,  # Default to True
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'checked': 'checked'})
    )

    package = forms.ModelChoiceField(
        label='Membership package',
        queryset=MembershipPackage.objects.none(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_renewal_package'}),
        help_text='Duration and suggested price come from the package.',
    )
    # Legacy plan label kept for MemberMembership.plan; set from package in clean().
    plan = forms.ChoiceField(
        choices=MEMBERSHIP_CHOICES,
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_renewal_plan'}),
    )
    months_duration = forms.IntegerField(
        label='Months duration',
        min_value=1,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_renewal_months_duration'}),
        help_text='Number of months for the plan (only for Custom packages)'
    )
    renewal_start_date = forms.DateField(
        label='Renewal start date',
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_renewal_start_date'}),
        help_text='Start date for the renewal'
    )
    renewal_end_date = forms.DateField(
        label='Renewal end date',
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'readonly': 'readonly', 'id': 'id_renewal_end_date'}),
        help_text='Filled automatically from package duration and start date'
    )
    add_on_days = forms.IntegerField(
        label='Add-on days',
        required=False,
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'id': 'id_renewal_add_on_days'}),
        help_text='Optional extra days beyond the package duration',
    )
    amount = forms.DecimalField(label='Amount', max_digits=10, decimal_places=2, required=False, widget=forms.NumberInput(attrs={'class': 'form-control'}))
    rem_amount = forms.DecimalField(label='Rem Amount', max_digits=10, decimal_places=2, required=False, widget=forms.NumberInput(attrs={'class': 'form-control'}))
    payment_method = forms.ChoiceField(
        label='Payment Method',
        choices=[
            ('', 'Select Payment Method'),
            ('CASH', 'Cash'),
            ('CARD', 'Card'),
            ('UPI', 'UPI'),
            ('BANK_TRANSFER', 'Bank Transfer')
        ],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    transaction_id = forms.CharField(
        label='Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference'})
    )
    notes = forms.CharField(
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        required=False,
        help_text="Optional notes about this renewal"
    )

    renew_pp = forms.BooleanField(
        label='Renew Personal Programme (PP) Membership?',
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    add_pp = forms.BooleanField(
        label='Add Personal Programme (PP) Membership?',
        required=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    pp_package = forms.ModelChoiceField(
        label='PP package',
        queryset=MembershipPackage.objects.none(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_pp_renewal_package'}),
    )
    pp_plan = forms.ChoiceField(
        label='PP Plan',
        choices=MEMBERSHIP_CHOICES,
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_pp_renewal_plan'}),
    )
    pp_start_date = forms.DateField(label='Renewal start date', required=False, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_pp_renewal_start_date'}), help_text='Start date for the renewal')
    pp_end_date = forms.DateField(label='Renewal end date', required=False, widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'readonly': 'readonly', 'id': 'id_pp_renewal_end_date'}), help_text='Filled automatically from PP package and start date')
    pp_amount = forms.DecimalField(label='Amount', max_digits=10, decimal_places=2, required=False, widget=forms.NumberInput(attrs={'class': 'form-control'}))
    pp_rem_amount = forms.DecimalField(label='Rem Amount', max_digits=10, decimal_places=2, required=False, widget=forms.NumberInput(attrs={'class': 'form-control'}))
    pp_notes = forms.CharField(label='Notes', widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}), required=False, help_text="Optional notes about this renewal")
    pp_payment_method = forms.ChoiceField(
        label='PP Payment Method',
        choices=[
            ('', 'Select Payment Method'),
            ('CASH', 'Cash'),
            ('CARD', 'Card'),
            ('UPI', 'UPI'),
            ('BANK_TRANSFER', 'Bank Transfer')
        ],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    pp_transaction_id = forms.CharField(
        label='PP Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference'})
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        active = MembershipPackage.objects.filter(is_active=True).order_by('sort_order', 'name')
        self.fields['package'].queryset = active.filter(program_type='GP')
        self.fields['pp_package'].queryset = active.filter(program_type='PP')
        self.fields['package'].label_from_instance = (
            lambda obj: f'{obj.name} — ₹{obj.base_rate} / {obj.get_duration_display_label()}'
        )
        self.fields['pp_package'].label_from_instance = (
            lambda obj: f'{obj.name} — ₹{obj.base_rate} / {obj.get_duration_display_label()}'
        )

    def clean(self):
        cleaned_data = super().clean()
        
        # Use centralized date validation from the model
        from .models import MemberMembership
        
        # Get which program is selected
        selected_program = cleaned_data.get('program_selection')
        
        # Only validate if a program is actually selected
        if not selected_program:
            # No program selected, don't validate any fields
            return cleaned_data
        
        # Validate GP fields ONLY if GP is selected
        if selected_program == 'GP':
            package = cleaned_data.get('package')
            gp_start_date = cleaned_data.get('renewal_start_date')
            add_on = cleaned_data.get('add_on_days') or 0
            if not package:
                self.add_error('package', 'Select a membership package.')
            elif gp_start_date:
                cleaned_data['plan'] = package.legacy_plan_label()
                cleaned_data['renewal_end_date'] = package.compute_end_date(
                    gp_start_date, add_on_days=add_on
                )
            gp_end_date = cleaned_data.get('renewal_end_date')
            if gp_start_date and gp_end_date:
                is_valid, error_msg = MemberMembership.validate_date_range(gp_start_date, gp_end_date)
                if not is_valid:
                    self.add_error('renewal_end_date', error_msg)
            
            # Only validate GP required fields if GP is selected
            if not gp_start_date:
                self.add_error('renewal_start_date', 'This field is required.')
            if not cleaned_data.get('amount'):
                self.add_error('amount', 'This field is required.')
            if not cleaned_data.get('payment_method'):
                self.add_error('payment_method', 'This field is required.')
        
        # Validate PP fields ONLY if PP is selected
        if selected_program == 'PP':
            pp_package = cleaned_data.get('pp_package')
            pp_start_date = cleaned_data.get('pp_start_date')
            if not pp_package:
                self.add_error('pp_package', 'Select a PP package.')
            elif pp_start_date:
                cleaned_data['pp_plan'] = pp_package.legacy_plan_label()
                cleaned_data['pp_end_date'] = pp_package.compute_end_date(pp_start_date)
            pp_end_date = cleaned_data.get('pp_end_date')
            if pp_start_date and pp_end_date:
                is_valid, error_msg = MemberMembership.validate_date_range(pp_start_date, pp_end_date)
                if not is_valid:
                    self.add_error('pp_end_date', error_msg)
            
            # Only validate PP required fields if PP is selected
            if not pp_start_date:
                self.add_error('pp_start_date', 'This field is required.')
            if not cleaned_data.get('pp_amount'):
                self.add_error('pp_amount', 'This field is required.')
            if not cleaned_data.get('pp_payment_method'):
                self.add_error('pp_payment_method', 'This field is required.')
        
        return cleaned_data

class MembershipRenewalForm(forms.Form):
    MEMBERSHIP_CHOICES = [
        ('1 Day', '1 Day'),
        ('Monthly', 'Monthly'),
        ('Quarterly', 'Quarterly'),
        ('Annual', 'Annual'),
        ('Custom', 'Custom'),
    ]
    plan = forms.ChoiceField(
        choices=MEMBERSHIP_CHOICES,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_renewal_plan'})
    )
    months_duration = forms.IntegerField(
        label='Months duration',
        min_value=1,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_renewal_months_duration'}),
        help_text='Number of months for the plan (only for Custom)'
    )
    renewal_start_date = forms.DateField(
        label='Renewal start date',
        required=True,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_renewal_start_date'}),
        help_text='Start date for the renewal'
    )
    renewal_end_date = forms.DateField(
        label='Renewal end date',
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'readonly': 'readonly', 'id': 'id_renewal_end_date'}),
        help_text='Calculated end date for the renewal'
    )
    amount = forms.DecimalField(label='Amount', max_digits=10, decimal_places=2, required=False, widget=forms.NumberInput(attrs={'class': 'form-control'}))
    rem_amount = forms.DecimalField(label='Rem Amount', max_digits=10, decimal_places=2, required=False, widget=forms.NumberInput(attrs={'class': 'form-control'}))
    notes = forms.CharField(
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        required=False,
        help_text="Optional notes about this renewal"
    )

class PaymentRefundForm(forms.Form):
    amount = forms.DecimalField(
        label='Refund Amount',
        max_digits=10,
        decimal_places=2,
        required=True,
        widget=forms.NumberInput(attrs={'class': 'form-control'})
    )
    notes = forms.CharField(
        label='Refund Notes',
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        required=False,
        help_text='Optional notes about the refund'
    )

# Admin form to enforce required dates for MemberMembership without changing the model nullability
class MemberMembershipAdminForm(forms.ModelForm):
    class Meta:
        model = MemberMembership
        fields = ['member', 'membership_type', 'program_type', 'plan', 'start_date', 'end_date', 'notes']

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('start_date')
        end = cleaned.get('end_date')
        if not start:
            self.add_error('start_date', 'Start date is required.')
        if not end:
            self.add_error('end_date', 'End date is required.')
        if start and end:
            ok, msg = MemberMembership.validate_date_range(start, end)
            if not ok:
                self.add_error('end_date', msg)
        return cleaned

class EditMembershipForm(forms.ModelForm):
    """Form for editing a specific membership with overlap validation."""
    
    months_duration = forms.IntegerField(
        label='Months Duration',
        min_value=1,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_months_duration'}),
        help_text='Number of months for Custom plan'
    )
    
    # Payment fields
    amount = forms.DecimalField(
        label='Amount',
        max_digits=10,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'id': 'id_payment_amount'})
    )
    rem_amount = forms.DecimalField(
        label='Remaining Amount',
        max_digits=10,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'id': 'id_payment_rem_amount'})
    )
    payment_method = forms.ChoiceField(
        label='Payment Method',
        choices=[
            ('', 'Select Payment Method'),
            ('CASH', 'Cash'),
            ('CARD', 'Card'),
            ('UPI', 'UPI'),
            ('BANK_TRANSFER', 'Bank Transfer')
        ],
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_payment_method'})
    )
    transaction_id = forms.CharField(
        label='Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference', 'id': 'id_transaction_id'})
    )
    
    class Meta:
        model = MemberMembership
        fields = ['plan', 'start_date', 'end_date', 'assigned_trainer', 'notes']
        widgets = {
            'plan': forms.Select(attrs={'class': 'form-select', 'id': 'id_plan'}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_start_date'}),
            'end_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'id': 'id_end_date'}),
            'assigned_trainer': forms.Select(attrs={'class': 'form-select', 'id': 'id_assigned_trainer'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'plan': 'Plan',
            'start_date': 'Start Date',
            'end_date': 'End Date',
            'assigned_trainer': 'Assigned trainer',
            'notes': 'Notes',
        }
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Set plan choices
        self.fields['plan'].choices = MemberMembership.PLAN_CHOICES
        self.fields['assigned_trainer'].queryset = Employee.objects.filter(
            is_active=True,
            job_role=Employee.JOB_TRAINER,
        ).order_by('name')
        self.fields['assigned_trainer'].required = False
        self.fields['assigned_trainer'].empty_label = 'No trainer assigned'

        # Pre-fill months_duration if plan is Custom and we have dates
        if self.instance and self.instance.pk:
            if self.instance.plan == 'Custom' and self.instance.start_date and self.instance.end_date:
                from dateutil.relativedelta import relativedelta
                delta = relativedelta(self.instance.end_date, self.instance.start_date)
                months = delta.years * 12 + delta.months
                if months > 0:
                    self.fields['months_duration'].initial = months
            
            # Pre-fill payment fields from the payment linked to this membership period
            payment = (
                PaymentHistory.objects
                .filter(period=self.instance, refers_to__isnull=True)
                .order_by('payment_date', 'id')
                .first()
            )
            
            if payment:
                self.fields['amount'].initial = payment.amount
                self.fields['rem_amount'].initial = payment.rem_amount
                self.fields['payment_method'].initial = payment.payment_method
                self.fields['transaction_id'].initial = payment.transaction_id
    
    def clean(self):
        from dateutil.relativedelta import relativedelta
        from datetime import timedelta
        
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        plan = cleaned_data.get('plan')
        months_duration = cleaned_data.get('months_duration')
        
        # Auto-calculate end_date based on plan and start_date
        if start_date and plan:
            if plan == '1 Day':
                calculated_end_date = start_date + timedelta(days=1)
            elif plan == 'Monthly':
                calculated_end_date = start_date + relativedelta(months=1)
            elif plan == 'Quarterly':
                calculated_end_date = start_date + relativedelta(months=3)
            elif plan == 'Annual':
                calculated_end_date = start_date + relativedelta(months=12)
            elif plan == 'Custom':
                months = months_duration or 1
                calculated_end_date = start_date + relativedelta(months=months)
            else:
                calculated_end_date = start_date + relativedelta(months=1)  # Default to monthly
            
            # Use calculated end_date if end_date is not provided or if it's different
            if not end_date or end_date != calculated_end_date:
                cleaned_data['end_date'] = calculated_end_date
                end_date = calculated_end_date
        
        # Validate date range
        if start_date and end_date:
            is_valid, error_msg = MemberMembership.validate_date_range(start_date, end_date)
            if not is_valid:
                self.add_error('end_date', error_msg)
            else:
                # Validate overlap excluding current membership
                member = self.instance.member if self.instance else None
                if member:
                    is_valid, error_msg = MemberMembership.validate_membership_overlap(
                        member=member,
                        membership_type=self.instance.membership_type,
                        program_type=self.instance.program_type,
                        start_date=start_date,
                        end_date=end_date,
                        exclude_period_id=self.instance.pk
                    )
                    if not is_valid:
                        self.add_error('end_date', error_msg)
        
        return cleaned_data


class TransferMembershipForm(forms.Form):
    """Form for transferring a membership from one member to another."""
    target_member = forms.ModelChoiceField(
        queryset=Member.objects.all(),
        label='Transfer To Member',
        required=True,
        widget=forms.Select(attrs={
            'class': 'form-select',
            'id': 'id_target_member',
            'data-live-search': 'true'
        }),
        help_text='Search and select the member to transfer this membership to'
    )
    
    def __init__(self, *args, source_member=None, source_membership=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_member = source_member
        self.source_membership = source_membership
        
        # Exclude the source member from the queryset
        if source_member:
            self.fields['target_member'].queryset = Member.objects.exclude(pk=source_member.pk).order_by('name')
        
        # Customize the display to show name and reg_no
        self.fields['target_member'].label_from_instance = lambda obj: f"{obj.name} (Reg No: {obj.reg_no})"
    start_date = forms.DateField(
        label='Start Date',
        required=True,
        input_formats=['%d-%m-%Y'],
        widget=forms.DateInput(
            format='%d-%m-%Y',
            attrs={
                'class': 'form-control',
                'type': 'text',
                'placeholder': 'DD-MM-YYYY',
                'pattern': '\\d{2}-\\d{2}-\\d{4}',
                'id': 'id_transfer_start_date'
            }
        ),
        help_text='Start date for the transferred membership (DD-MM-YYYY)'
    )
    end_date = forms.DateField(
        label='End Date',
        required=True,
        input_formats=['%d-%m-%Y'],
        widget=forms.DateInput(
            format='%d-%m-%Y',
            attrs={
                'class': 'form-control',
                'type': 'text',
                'placeholder': 'DD-MM-YYYY',
                'pattern': '\\d{2}-\\d{2}-\\d{4}',
                'id': 'id_transfer_end_date'
            }
        ),
        help_text='End date for the transferred membership (DD-MM-YYYY)'
    )
    
    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        target_member = cleaned_data.get('target_member')
        
        # Validate date range
        if start_date and end_date:
            is_valid, error_msg = MemberMembership.validate_date_range(start_date, end_date)
            if not is_valid:
                self.add_error('end_date', error_msg)
            else:
                # Validate overlap for target member
                if target_member and self.source_membership:
                    # Check for overlapping memberships of the same type
                    conflict = MemberMembership.find_same_type_overlap(
                        member=target_member,
                        membership_type=self.source_membership.membership_type,
                        program_type=self.source_membership.program_type,
                        start_date=start_date,
                        end_date=end_date,
                        exclude_period_id=None
                    )
                    if conflict:
                        self.add_error('end_date', 
                            f"Target member already has an overlapping {self.source_membership.get_program_type_display()} membership "
                            f"({conflict.start_date} to {conflict.end_date}). Please choose a non-overlapping date range.")
        
        return cleaned_data


class BulkBccEmailForm(forms.Form):
    subject = forms.CharField(
        max_length=200,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. Gym holiday hours this week',
        }),
    )
    body = forms.CharField(
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 10,
            'placeholder': 'Write your announcement…',
        }),
        help_text='Plain text only. Members receive this via BCC (they will not see each other).',
    )

    def clean_subject(self):
        subject = (self.cleaned_data.get('subject') or '').strip()
        if not subject:
            raise forms.ValidationError('Subject is required.')
        return subject

    def clean_body(self):
        body = (self.cleaned_data.get('body') or '').strip()
        if not body:
            raise forms.ValidationError('Message body is required.')
        return body


class MemberBodyProfileForm(forms.ModelForm):
    class Meta:
        model = MemberBodyProfile
        fields = [
            'age', 'sex', 'height_cm', 'weight_kg', 'goal', 'activity_level',
            'workouts_per_week', 'equipment', 'diet_preference', 'injuries_notes',
        ]
        widgets = {
            'age': forms.NumberInput(attrs={'class': 'form-control', 'min': 14, 'max': 90}),
            'sex': forms.Select(attrs={'class': 'form-select'}),
            'height_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': 100, 'max': 250}),
            'weight_kg': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': 30, 'max': 250}),
            'goal': forms.Select(attrs={'class': 'form-select'}),
            'activity_level': forms.Select(attrs={'class': 'form-select'}),
            'workouts_per_week': forms.NumberInput(attrs={'class': 'form-control', 'min': 2, 'max': 6}),
            'equipment': forms.Select(attrs={'class': 'form-select'}),
            'diet_preference': forms.Select(attrs={'class': 'form-select'}),
            'injuries_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Optional injuries or limitations'}),
        }

    def clean_age(self):
        age = self.cleaned_data['age']
        if age < 14 or age > 90:
            raise forms.ValidationError('Age must be between 14 and 90.')
        return age

    def clean_workouts_per_week(self):
        n = self.cleaned_data['workouts_per_week']
        if n < 2 or n > 6:
            raise forms.ValidationError('Workouts per week must be between 2 and 6.')
        return n

    def clean_height_cm(self):
        h = self.cleaned_data['height_cm']
        if h < 100 or h > 250:
            raise forms.ValidationError('Height must be between 100 and 250 cm.')
        return h

    def clean_weight_kg(self):
        w = self.cleaned_data['weight_kg']
        if w < 30 or w > 250:
            raise forms.ValidationError('Weight must be between 30 and 250 kg.')
        return w


# --- Multi-step member registration wizard forms ---

class MemberRegistrationPersonalForm(forms.Form):
    REG_NO_SERIES_CHOICES = MemberForm.REG_NO_SERIES_CHOICES
    name = forms.CharField(max_length=100, widget=forms.TextInput(attrs={'class': 'form-control'}))
    phone = forms.CharField(
        required=False,
        max_length=20,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '10-digit mobile (stored as +91…)',
            'inputmode': 'numeric',
        }),
        help_text='Indian mobile. Saved as E.164 (+91…). Device PIN uses the 10 digits.',
    )
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={'class': 'form-control'}))
    gender = forms.ChoiceField(
        required=False,
        choices=[('', '---------')] + list(Member.GENDER_CHOICES),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    dob = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    aadhaar_number = forms.CharField(
        required=False,
        max_length=12,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'inputmode': 'numeric',
            'maxlength': '12',
        }),
    )
    reg_no_series = forms.ChoiceField(
        choices=REG_NO_SERIES_CHOICES,
        initial='A',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    referred_by = ReferrerChoiceField(
        queryset=Member.objects.none(),
        required=False,
        empty_label='--------- (optional)',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_referred_by'}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['referred_by'].queryset = Member.objects.order_by('name', 'reg_no')

    def clean_phone(self):
        from members.utils.phone import normalize_member_phone

        raw = self.cleaned_data.get('phone')
        try:
            phone = normalize_member_phone(raw)
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if phone and Member.objects.filter(phone=phone).exists():
            raise forms.ValidationError('This phone number is already used by another member.')
        return phone

    def clean_aadhaar_number(self):
        aadhaar = self.cleaned_data.get('aadhaar_number')
        if aadhaar:
            digits = ''.join(c for c in str(aadhaar) if c.isdigit())
            if len(digits) != 12:
                raise forms.ValidationError('Aadhaar number must be exactly 12 digits when provided.')
            return digits
        return aadhaar


class MembershipPackageForm(forms.ModelForm):
    class Meta:
        model = MembershipPackage
        fields = [
            'name',
            'category',
            'program_type',
            'duration_value',
            'duration_unit',
            'session_limit',
            'rack_rate',
            'base_rate',
            'tax_rate_percent',
            'is_active',
            'sort_order',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'program_type': forms.Select(attrs={'class': 'form-select'}),
            'duration_value': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'duration_unit': forms.Select(attrs={'class': 'form-select'}),
            'session_limit': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'rack_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'base_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'tax_rate_percent': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'sort_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }


class MemberRegistrationPlanForm(forms.Form):
    PROGRAM_CHOICES = MemberForm.PROGRAM_CHOICES
    MEMBERSHIP_CHOICES = MemberForm.MEMBERSHIP_CHOICES
    program_selection = forms.ChoiceField(
        label='Program to create',
        choices=PROGRAM_CHOICES,
        initial='GP',
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    package = forms.ModelChoiceField(
        label='Membership package',
        queryset=MembershipPackage.objects.none(),
        required=True,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_package'}),
        help_text='Duration and suggested price come from the package.',
    )
    # Kept for backward-compatible session/create pipeline; set from package in clean().
    membership_plan = forms.ChoiceField(
        label='Legacy plan label',
        choices=MEMBERSHIP_CHOICES,
        required=False,
        widget=forms.HiddenInput(),
    )
    months_duration = forms.IntegerField(
        label='Months duration (Custom package only)',
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    membership_start_date = forms.DateField(
        label='Start date',
        initial=date.today,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'class': 'form-control', 'type': 'date'},
        ),
    )
    membership_end_date = forms.DateField(
        label='End date',
        required=False,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={
                'class': 'form-control',
                'type': 'date',
                'readonly': 'readonly',
            },
        ),
        help_text='Filled automatically from package duration and start date.',
    )
    add_on_days = forms.IntegerField(
        label='Add-on days',
        required=False,
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        help_text='Optional extra days beyond the package duration.',
    )
    add_pp = forms.BooleanField(
        required=False,
        label='Also add a Personal Programme (PP) on top of this?',
        help_text='Only for General Programme. Shows a second package block for PP.',
    )
    pp_package = forms.ModelChoiceField(
        label='PP package',
        queryset=MembershipPackage.objects.none(),
        required=False,
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_pp_package'}),
    )
    pp_plan = forms.ChoiceField(
        label='PP legacy plan',
        choices=MEMBERSHIP_CHOICES,
        required=False,
        widget=forms.HiddenInput(),
    )
    pp_months_duration = forms.IntegerField(
        label='PP months duration (Custom only)',
        required=False,
        min_value=1,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    pp_start_date = forms.DateField(
        label='PP start date',
        required=False,
        initial=date.today,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'class': 'form-control', 'type': 'date'},
        ),
    )
    pp_end_date = forms.DateField(
        label='PP end date',
        required=False,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={
                'class': 'form-control',
                'type': 'date',
                'readonly': 'readonly',
            },
        ),
        help_text='Filled automatically from PP package and start date.',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        active = MembershipPackage.objects.filter(is_active=True).order_by('sort_order', 'name')
        self.fields['package'].queryset = active
        self.fields['pp_package'].queryset = active.filter(program_type='PP')
        # Prefill package list labels with price hint
        self.fields['package'].label_from_instance = (
            lambda obj: f'{obj.name} — ₹{obj.base_rate} / {obj.get_duration_display_label()}'
        )
        self.fields['pp_package'].label_from_instance = (
            lambda obj: f'{obj.name} — ₹{obj.base_rate} / {obj.get_duration_display_label()}'
        )

    def clean(self):
        cleaned = super().clean()
        program = cleaned.get('program_selection') or 'GP'
        package = cleaned.get('package')
        start = cleaned.get('membership_start_date')
        add_on = cleaned.get('add_on_days') or 0

        if package:
            if package.program_type and package.program_type != program and not cleaned.get('add_pp'):
                # Soft preference: allow override but sync program from package when mismatch is obvious
                pass
            cleaned['membership_plan'] = package.legacy_plan_label()
            if start and not cleaned.get('membership_end_date'):
                cleaned['membership_end_date'] = package.compute_end_date(start, add_on_days=add_on)
            elif start and package and cleaned.get('membership_end_date') is None:
                cleaned['membership_end_date'] = package.compute_end_date(start, add_on_days=add_on)
            # Always recompute end from package when package+start present (authoritative)
            if start:
                cleaned['membership_end_date'] = package.compute_end_date(start, add_on_days=add_on)
            cleaned['package_id'] = package.pk
            cleaned['suggested_amount'] = package.base_rate
        elif cleaned.get('membership_plan') and start and not cleaned.get('membership_end_date'):
            from dateutil.relativedelta import relativedelta
            from datetime import timedelta

            plan = cleaned.get('membership_plan')
            if plan == '1 Day':
                cleaned['membership_end_date'] = start + timedelta(days=1)
            elif plan == 'Monthly':
                cleaned['membership_end_date'] = start + relativedelta(months=1)
            elif plan == 'Quarterly':
                cleaned['membership_end_date'] = start + relativedelta(months=3)
            elif plan == 'Annual':
                cleaned['membership_end_date'] = start + relativedelta(months=12)
            elif plan == 'Custom':
                cleaned['membership_end_date'] = start + relativedelta(
                    months=cleaned.get('months_duration') or 1
                )

        if start and cleaned.get('membership_end_date'):
            ok, msg = MemberMembership.validate_date_range(start, cleaned['membership_end_date'])
            if not ok:
                self.add_error('membership_end_date', msg)

        if cleaned.get('add_pp') or program == 'PP':
            pp_package = cleaned.get('pp_package')
            if program == 'PP' and package:
                pp_package = package
                cleaned['pp_package'] = package
            pp_start = cleaned.get('pp_start_date') or start
            cleaned['pp_start_date'] = pp_start
            if pp_package and pp_start:
                cleaned['pp_plan'] = pp_package.legacy_plan_label()
                cleaned['pp_end_date'] = pp_package.compute_end_date(pp_start)
                cleaned['pp_package_id'] = pp_package.pk
                cleaned['suggested_pp_amount'] = pp_package.base_rate
            elif program == 'PP' and not package:
                self.add_error('package', 'Select a Personal Training package.')
            elif cleaned.get('add_pp') and not pp_package:
                self.add_error('pp_package', 'Select a PP package or uncheck add PP.')

        return cleaned


class MemberRegistrationPaymentForm(forms.Form):
    PAYMENT_METHODS = [
        ('', 'Select Payment Method'),
        ('CASH', 'Cash'),
        ('CARD', 'Card'),
        ('UPI', 'UPI'),
        ('BANK_TRANSFER', 'Bank Transfer'),
    ]
    amount = forms.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    rem_amount = forms.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    payment_method = forms.ChoiceField(
        choices=PAYMENT_METHODS,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    transaction_id = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional reference'}),
    )
    pp_amount = forms.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    pp_rem_amount = forms.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control'}),
    )
    pp_payment_method = forms.ChoiceField(
        choices=PAYMENT_METHODS,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    pp_transaction_id = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )


class MemberRegistrationDeviceForm(forms.Form):
    confirm_device_mapping = forms.BooleanField(
        required=True,
        label='Confirm device User ID / PIN mapping',
        help_text=(
            'Creates an explicit DeviceUserMapping. Terminal User ID will be the '
            '10-digit mobile (no +91). Leave unchecked only if this member has no phone.'
        ),
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def __init__(self, *args, phone=None, require_confirm=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.phone = phone
        if not require_confirm:
            self.fields['confirm_device_mapping'].required = False


class EmployeeForm(forms.ModelForm):
    class Meta:
        model = Employee
        fields = ['name', 'phone', 'email', 'job_role', 'activities', 'is_active', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'job_role': forms.Select(attrs={'class': 'form-select'}),
            'activities': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'PT, Yoga, …'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }


class StaffShiftForm(forms.ModelForm):
    class Meta:
        model = StaffShift
        fields = ['employee', 'work_date', 'start_time', 'end_time', 'notes']
        widgets = {
            'employee': forms.Select(attrs={'class': 'form-select'}),
            'work_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'start_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'notes': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['employee'].queryset = Employee.objects.filter(is_active=True).order_by('name')
        self.fields['end_time'].required = False

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('start_time')
        end = cleaned.get('end_time')
        if start and end and end == start:
            self.add_error('end_time', 'End time must be different from start time.')
        return cleaned
