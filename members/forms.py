from datetime import date
from decimal import Decimal

from django import forms
from .models import (
    Member,
    PaymentHistory,
    MemberMembership,
    MemberBodyProfile,
    MemberReportCard,
    MembershipPackage,
    Employee,
    StaffShift,
    Expense,
    Coupon,
    Device,
)


class ReferrerChoiceField(forms.ModelChoiceField):
    """Member picker labels: Name (Reg) - phone / email."""

    def label_from_instance(self, obj):
        phone = (obj.phone or '').strip() or '-'
        email = (obj.email or '').strip() or '-'
        return f"{obj.name} ({obj.reg_no}) - {phone} / {email}"


PAYMENT_METHOD_CHOICES = [
    ('', 'Select Payment Method'),
    ('CASH', 'Cash'),
    ('CARD', 'Card'),
    ('UPI', 'UPI'),
    ('BANK_TRANSFER', 'Bank Transfer'),
    ('ONLINE', 'Online'),
    ('WALLET', 'Wallet'),
    ('CHEQUE', 'Cheque'),
    ('OTHER', 'Other'),
]

# Method-specific sale payment inputs (transaction_id is declared on each sale form).
PAYMENT_METHOD_EXTRA_FIELD_NAMES = (
    'transaction_id',
    'bank_name',
    'cheque_number',
    'approve_code',
    'card_type',
    'upi_or_ref',
)


def visible_payment_extra_fields(payment_method):
    """Field names shown for a payment method (UI + clean stripping)."""
    method = (payment_method or '').strip().upper()
    if method == 'CARD':
        return frozenset({'card_type', 'approve_code', 'transaction_id'})
    if method in {'UPI', 'ONLINE', 'WALLET'}:
        return frozenset({'upi_or_ref', 'transaction_id'})
    if method == 'BANK_TRANSFER':
        return frozenset({'bank_name', 'transaction_id'})
    if method == 'CHEQUE':
        return frozenset({'cheque_number', 'bank_name'})
    return frozenset()


def strip_payment_extras_for_method(cleaned, payment_method):
    """Drop values for extras that do not apply to the selected payment method."""
    visible = visible_payment_extra_fields(payment_method)
    for name in PAYMENT_METHOD_EXTRA_FIELD_NAMES:
        if name not in visible and name in cleaned:
            cleaned[name] = '' if name != 'card_type' else ''
    return cleaned


CARD_TYPE_CHOICES = [
    ('', 'Select type of card'),
    ('CREDIT', 'Credit Card'),
    ('DEBIT', 'Debit Card'),
    ('MASTER', 'Master Card'),
    ('AMEX', 'AMEX Card'),
]


def payment_extra_fields(user=None):
    """Shared sale/renew payment extras (GymOWl Fresh/Renew sale parity)."""
    from django.utils import timezone
    from members.utils.gym_config import gym_config_allows
    _today = str(timezone.localdate())
    _min_date = {} if gym_config_allows(user, 'allow_back_date_invoice') else {'min': _today}
    return {
        'bank_name': forms.CharField(
            label='Bank Name',
            required=False,
            widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Bank Name'}),
        ),
        'cheque_number': forms.CharField(
            label='Cheque No',
            required=False,
            widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Cheque No'}),
        ),
        'approve_code': forms.CharField(
            label='Approve Code',
            required=False,
            widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Approve Code'}),
        ),
        'card_type': forms.ChoiceField(
            label='Type of card',
            choices=CARD_TYPE_CHOICES,
            required=False,
            widget=forms.Select(attrs={'class': 'form-select'}),
        ),
        'upi_or_ref': forms.CharField(
            label='UPI ID / payment reference',
            required=False,
            widget=forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. name@upi or online reference',
            }),
        ),
        'invoice_date': forms.DateField(
            label='Invoice Date',
            required=False,
            initial=timezone.localdate(),
            widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', **_min_date}),
        ),
        'payment_date': forms.DateField(
            label='Payment Date',
            required=False,
            initial=timezone.localdate(),
            widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', **_min_date}),
        ),
        'rem_amount_due_date': forms.DateField(
            label='Remaining Amount Due Date',
            required=False,
            widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        ),
        'apply_taxes': forms.BooleanField(
            label='Apply Taxes',
            required=False,
            initial=True,
            widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        ),
        'generate_invoice': forms.BooleanField(
            label='I want to make payment and generate invoice',
            required=False,
            initial=True,
            widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        ),
    }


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
        choices=PAYMENT_METHOD_CHOICES,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    transaction_id = forms.CharField(
        label='Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference'})
    )
    comments = forms.CharField(
        label='Comments',
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 2,
            'placeholder': 'Shown on invoice (e.g. AXIS QR)',
            'id': 'id_comments',
        }),
        help_text='Optional free text printed under Comments on the invoice.',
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
        choices=PAYMENT_METHOD_CHOICES,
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
        
        from members.profile_sections import document_accept_attr, document_hint_text, document_type_labels

        if 'name' in self.fields:
            self.fields['name'].required = False
            self.fields['name'].help_text = 'Auto-filled from first + last name when those are set.'
        if 'first_name' in self.fields:
            self.fields['first_name'].required = True
        if 'last_name' in self.fields:
            self.fields['last_name'].required = True
        if 'phone' in self.fields:
            self.fields['phone'].required = True
            self.fields['phone'].label = 'Mobile Number'
            self.fields['phone'].help_text = (
                'Indian mobile. Saved as E.164 (+91…). Door PIN / Client ID uses the last 10 digits.'
            )
        if 'aadhaar_number' in self.fields:
            self.fields['aadhaar_number'].required = False
            self.fields['aadhaar_number'].label = 'Aadhaar number (optional)'
        if 'gender' in self.fields:
            self.fields['gender'].required = True
            self.fields['gender'].choices = [('', '---------')] + list(Member.GENDER_CHOICES)
        if 'dob' in self.fields:
            self.fields['dob'].required = True
            self.fields['dob'].label = 'Birth Date'
        if 'blood_group' in self.fields:
            self.fields['blood_group'].choices = [('', '---------')] + list(Member.BLOOD_GROUP_CHOICES)
        if 'marital_status' in self.fields:
            self.fields['marital_status'].choices = [('', '---------')] + list(Member.MARITAL_CHOICES)
        _doc_labels = document_type_labels()
        _accept = document_accept_attr()
        _hint = document_hint_text()
        if 'aadhaar_document' in self.fields:
            self.fields['aadhaar_document'].label = _doc_labels.get('aadhaar', 'Aadhar Card')
            self.fields['aadhaar_document'].widget.attrs['accept'] = _accept
            self.fields['aadhaar_document'].help_text = _hint
        if 'vaccination_document' in self.fields:
            self.fields['vaccination_document'].label = _doc_labels.get('covid', 'Covid Vaccination')
            self.fields['vaccination_document'].widget.attrs['accept'] = _accept
            self.fields['vaccination_document'].help_text = _hint
        if 'is_vaccinated' in self.fields:
            self.fields['is_vaccinated'].label = 'Vaccination'
        if 'emergency_contact_name' in self.fields:
            self.fields['emergency_contact_name'].required = False
        if 'emergency_contact_number' in self.fields:
            self.fields['emergency_contact_number'].required = False
        if 'client_id' in self.fields:
            self.fields['client_id'].label = 'Client ID / Door PIN'
            self.fields['client_id'].required = False
            self.fields['client_id'].help_text = (
                'Always matches the 10-digit mobile (read-only). Not the Reg No.'
                + (
                    f' Current Reg No: {self.instance.reg_no}.'
                    if self.instance and self.instance.pk and self.instance.reg_no
                    else ''
                )
            )
            self.fields['client_id'].widget.attrs.update({
                'readonly': 'readonly',
                'tabindex': '-1',
            })
        # When editing (instance has pk), remove/hide membership fields
        if self.instance and self.instance.pk:
            # Prefill first/last from name when empty
            if not (self.instance.first_name or self.instance.last_name) and self.instance.name:
                bits = self.instance.name.strip().split(None, 1)
                self.initial.setdefault('first_name', bits[0] if bits else '')
                self.initial.setdefault('last_name', bits[1] if len(bits) > 1 else '')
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
            self.fields['referred_by'].label = 'Referred by / Member Referral'

    class Meta:
        model = Member
        fields = [
            'first_name', 'last_name', 'name', 'phone', 'email', 'gender', 'dob',
            'aadhaar_number', 'client_id', 'address',
            'emergency_contact_name', 'emergency_contact_number',
            'marital_status', 'anniversary_date',
            'is_vaccinated', 'vaccination_document',
            'has_aadhaar_card', 'aadhaar_document',
            'gstin', 'firm_name', 'firm_employee_name', 'firm_address',
            'blood_group',
            'referred_by',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'}),
            'last_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'}),
            'name': forms.HiddenInput(),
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
            'client_id': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '10-digit mobile / Door PIN',
                'inputmode': 'numeric',
            }),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Type your Address here...'}),
            'emergency_contact_name': forms.TextInput(attrs={'class': 'form-control'}),
            'emergency_contact_number': forms.TextInput(attrs={'class': 'form-control'}),
            'marital_status': forms.Select(attrs={'class': 'form-select'}),
            'anniversary_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'is_vaccinated': forms.NullBooleanSelect(attrs={'class': 'form-select'}),
            'vaccination_document': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.jpg,.jpeg,.png,.pdf'}),
            'has_aadhaar_card': forms.NullBooleanSelect(attrs={'class': 'form-select'}),
            'aadhaar_document': forms.ClearableFileInput(attrs={'class': 'form-control', 'accept': '.jpg,.jpeg,.png,.pdf'}),
            'gstin': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter GSTIN No.'}),
            'firm_name': forms.TextInput(attrs={'class': 'form-control'}),
            'firm_employee_name': forms.TextInput(attrs={'class': 'form-control'}),
            'firm_address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'blood_group': forms.Select(attrs={'class': 'form-select'}),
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
        from members.utils.phone import terminal_pin

        cleaned_data = super().clean()

        first = (cleaned_data.get('first_name') or '').strip()
        last = (cleaned_data.get('last_name') or '').strip()
        if first or last:
            cleaned_data['name'] = f'{first} {last}'.strip()
        elif not cleaned_data.get('name'):
            self.add_error('first_name', 'First name is required.')
            self.add_error('last_name', 'Last name is required.')

        # Door PIN / Client ID always follows phone (same as Add / Renew).
        try:
            cleaned_data['client_id'] = terminal_pin(cleaned_data.get('phone')) or ''
        except ValueError:
            cleaned_data['client_id'] = cleaned_data.get('client_id') or ''

        has_aadhaar = bool(cleaned_data.get('aadhaar_number')) or bool(
            cleaned_data.get('aadhaar_document')
            or getattr(self.instance, 'aadhaar_document', None)
        )
        cleaned_data['has_aadhaar_card'] = has_aadhaar

        # When editing (instance has pk), skip all membership validation
        if self.instance and self.instance.pk:
            return cleaned_data

        # For new members only: validate membership fields
        from .models import MemberMembership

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
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'class': 'form-control', 'type': 'date'},
        )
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
    coupon_code = forms.CharField(
        required=False,
        label='Coupon code',
        help_text='Optional. On save, reduces payable and records the discount (same as renew / new sale).',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. SUMMER25',
            'autocomplete': 'off',
        }),
    )

    # Optional field to link payment with a membership period (only when adding)
    period = forms.ModelChoiceField(
        queryset=MemberMembership.objects.none(),
        required=False,
        label='Membership period',
        help_text='Optional. Used when printing the invoice.',
        widget=forms.Select(attrs={'class': 'form-select'}),
        empty_label='-- No membership period --'
    )
    
    def __init__(self, *args, member=None, is_adding=False, user=None, **kwargs):
        from django.utils import timezone
        from .models import GymProfileSettings
        from members.utils.gym_config import gym_config_allows
        super().__init__(*args, **kwargs)
        self.member = member
        self.is_adding = is_adding
        self.user = user
        self._resolved_coupon = None
        self._coupon_discount = None
        self._coupon_originals = None
        gym = GymProfileSettings.load()
        if not gym_config_allows(user, 'allow_back_date_invoice'):
            self.fields['payment_date'].widget.attrs['min'] = str(timezone.localdate())
            if 'invoice_date' in self.fields:
                self.fields['invoice_date'].widget.attrs['min'] = str(timezone.localdate())
        else:
            self.fields['payment_date'].widget.attrs.pop('min', None)
            if 'invoice_date' in self.fields:
                self.fields['invoice_date'].widget.attrs.pop('min', None)
        if not self.is_bound and not getattr(self.instance, 'pk', None):
            today = timezone.localdate()
            self.fields['payment_date'].initial = today
            if 'invoice_date' in self.fields:
                self.fields['invoice_date'].initial = today
            self.fields['payment_method'].initial = 'OTHER'
            if 'apply_taxes' in self.fields:
                self.fields['apply_taxes'].initial = bool(gym.apply_gst)
        if 'card_type' in self.fields:
            self.fields['card_type'].widget = forms.Select(
                choices=CARD_TYPE_CHOICES,
                attrs={'class': 'form-select'},
            )

        # Only show period / coupon when adding a new payment (not editing)
        if not is_adding:
            if 'period' in self.fields:
                del self.fields['period']
            if 'coupon_code' in self.fields:
                del self.fields['coupon_code']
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

    def clean(self):
        cleaned = super().clean()
        method = cleaned.get('payment_method')
        strip_payment_extras_for_method(cleaned, method)
        if method == 'CHEQUE' and not (cleaned.get('cheque_number') or '').strip():
            self.add_error('cheque_number', 'Cheque number is required for cheque payments.')
        rem = cleaned.get('rem_amount') or 0
        if rem > 0 and not cleaned.get('rem_amount_due_date'):
            self.add_error('rem_amount_due_date', 'Required when remaining amount is greater than 0.')
        paid = cleaned.get('amount') or 0
        if paid <= 0 and rem <= 0:
            self.add_error('amount', 'Enter the amount collected, or a remaining balance with a due date.')
        code = (cleaned.get('coupon_code') or '').strip()
        if not code or not self.is_adding:
            return cleaned
        from django.core.exceptions import ValidationError as DjangoValidationError
        from members.utils.coupons import apply_coupon_to_cleaned

        try:
            coupon, discount, originals = apply_coupon_to_cleaned(cleaned)
        except DjangoValidationError as exc:
            msg = exc.messages[0] if getattr(exc, 'messages', None) else str(exc)
            self.add_error('coupon_code', msg)
            return cleaned
        self._resolved_coupon = coupon
        self._coupon_discount = discount
        self._coupon_originals = originals
        return cleaned

    class Meta:
        model = PaymentHistory
        fields = [
            'payment_date', 'invoice_date', 'amount', 'rem_amount', 'rem_amount_due_date',
            'discount_amount', 'surcharge_amount', 'apply_taxes', 'generate_invoice',
            'payment_type', 'payment_method', 'transaction_id',
            'bank_name', 'cheque_number', 'approve_code', 'card_type', 'upi_or_ref',
            'notes', 'period',
        ]
        labels = {
            'rem_amount': 'Remaining Amount',
            'payment_method': 'Payment Method',
            'transaction_id': 'Transaction ID',
            'invoice_date': 'Invoice Date',
            'notes': 'Comments',
        }
        widgets = {
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_amount', 'step': '0.01', 'min': '0'}),
            'rem_amount': forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_rem_amount', 'step': '0.01', 'min': '0'}),
            'payment_method': forms.Select(attrs={'class': 'form-select', 'id': 'id_payment_method'}),
            'transaction_id': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional reference'}),
            'discount_amount': forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_discount_amount', 'step': '0.01', 'min': '0', 'placeholder': '0.00'}),
            'invoice_date': forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
            'surcharge_amount': forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_surcharge_amount', 'step': '0.01', 'min': '0'}),
            'apply_taxes': forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_apply_taxes'}),
            'rem_amount_due_date': forms.DateInput(
                format='%Y-%m-%d',
                attrs={'class': 'form-control', 'type': 'date', 'id': 'id_rem_amount_due_date'},
            ),
            'notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Shown on invoice (e.g. AXIS QR)',
            }),
        }
        help_texts = {
            'notes': 'Optional free text printed under Comments on the invoice.',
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
        widget=forms.Select(attrs={
            'class': 'form-select',
            'id': 'id_renewal_package',
        }),
        help_text='Duration and suggested price come from the package.',
    )
    # Legacy plan label kept for MemberMembership.plan; set from package in clean().
    plan = forms.ChoiceField(
        choices=MEMBERSHIP_CHOICES,
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_renewal_plan'}),
    )
    # Package duration is authoritative; months kept only for session/create compat.
    months_duration = forms.IntegerField(
        required=False,
        min_value=1,
        widget=forms.HiddenInput(attrs={'id': 'id_renewal_months_duration'}),
    )
    renewal_start_date = forms.DateField(
        label='Renewal start date',
        required=False,
        widget=forms.DateInput(attrs={
            'class': 'form-control',
            'type': 'date',
            'id': 'id_renewal_start_date',
            'autocomplete': 'off',
        }),
        help_text='Use the calendar to pick any date, including past dates when back-dating is allowed.',
    )
    renewal_end_date = forms.DateField(
        label='Renewal end date',
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date', 'readonly': 'readonly', 'id': 'id_renewal_end_date'}),
        help_text='Filled automatically from package duration and start date',
    )
    add_on_days = forms.IntegerField(
        label='Add-on days',
        required=False,
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'id': 'id_renewal_add_on_days'}),
        help_text='Optional extra days beyond the package duration',
    )
    discount_amount = forms.DecimalField(
        label='Manual discount (₹)',
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        initial=0,
        help_text='Or use a coupon below — not both. Coupon replaces this value when applied.',
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0', 'id': 'id_renewal_discount'}),
    )
    coupon_code = forms.CharField(
        required=False,
        label='Coupon code',
        help_text='Optional. Replaces manual discount when valid.',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. SUMMER25',
            'autocomplete': 'off',
        }),
    )
    amount = forms.DecimalField(
        label='Amount paid today (₹)',
        max_digits=10,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_amount'}),
    )
    rem_amount = forms.DecimalField(
        label='Remaining balance (₹)',
        max_digits=10,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_rem_amount'}),
        help_text='Auto-fills as payable minus amount paid.',
    )
    payment_method = forms.ChoiceField(
        label='Payment Method',
        choices=PAYMENT_METHOD_CHOICES,
        required=False,
        initial='OTHER',
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    transaction_id = forms.CharField(
        label='Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference'})
    )
    notes = forms.CharField(
        label='Comments',
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Shown on invoice (e.g. AXIS QR)',
        }),
        required=False,
        help_text='Optional free text printed under Comments on the invoice.',
    )
    trainer = forms.ModelChoiceField(
        label='Trainer',
        queryset=Employee.objects.none(),
        required=False,
        empty_label='--------- (optional)',
        widget=forms.Select(attrs={'class': 'form-select'}),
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
    pp_notes = forms.CharField(
        label='Comments',
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Shown on invoice (e.g. AXIS QR)',
        }),
        required=False,
        help_text='Optional free text printed under Comments on the invoice.',
    )
    pp_payment_method = forms.ChoiceField(
        label='PP Payment Method',
        choices=PAYMENT_METHOD_CHOICES,
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    pp_transaction_id = forms.CharField(
        label='PP Transaction ID',
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional transaction reference'})
    )

    def __init__(self, *args, member=None, user=None, **kwargs):
        from members.sale_profile import sale_profile_fields, member_sale_profile_initial
        from members.utils.gym_config import gym_config_allows

        super().__init__(*args, **kwargs)
        self.member = member
        self.user = user
        self._resolved_coupon = None
        self._coupon_discount = None
        self._coupon_originals = None
        for name, field in payment_extra_fields(user=user).items():
            self.fields[name] = field
        for name, field in sale_profile_fields().items():
            self.fields[name] = field
        active = MembershipPackage.objects.filter(is_active=True).order_by('sort_order', 'name')
        self.fields['package'].queryset = active.filter(program_type='GP')
        self.fields['pp_package'].queryset = active.filter(program_type='PP')
        self.fields['trainer'].queryset = Employee.objects.filter(
            is_active=True,
        ).filter(Employee.trainer_q()).order_by('name')
        self.fields['package'].label_from_instance = (
            lambda obj: (
                f'{obj.get_category_display()} · {obj.name} — ₹{obj.rack_rate} / '
                f'{obj.get_duration_display_label()}'
            )
        )
        self.fields['pp_package'].label_from_instance = (
            lambda obj: f'{obj.name} — ₹{obj.rack_rate} / {obj.get_duration_display_label()}'
        )
        if member is not None and not self.is_bound:
            for key, value in member_sale_profile_initial(member).items():
                if key in self.fields:
                    self.fields[key].initial = value
        from django.utils import timezone as _tz
        from .models import GymProfileSettings
        _today = _tz.localdate()
        _today_str = str(_today)
        _gym = GymProfileSettings.load()
        _allow_past_start = gym_config_allows(user, 'allow_change_package_start_date')
        if not self.is_bound and 'apply_taxes' in self.fields:
            self.fields['apply_taxes'].initial = bool(_gym.apply_gst)
        for _fname in ('renewal_start_date', 'pp_start_date'):
            if _fname not in self.fields:
                continue
            if not self.is_bound and self.fields[_fname].initial is None:
                self.fields[_fname].initial = _today
            _attrs = self.fields[_fname].widget.attrs
            # Keep calendar usable — do not set readonly/max=today.
            _attrs.pop('readonly', None)
            _attrs.pop('max', None)
            if _allow_past_start:
                _attrs.pop('min', None)
            else:
                _attrs['min'] = _today_str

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
        
        # PP as primary programme, or GP cart with add-on / renew PP on the same invoice
        want_pp = (
            selected_program == 'PP'
            or cleaned_data.get('add_pp')
            or cleaned_data.get('renew_pp')
        )
        if want_pp:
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

            if not pp_start_date:
                self.add_error('pp_start_date', 'This field is required.')
            if not cleaned_data.get('pp_amount'):
                self.add_error('pp_amount', 'This field is required.')
            # Standalone PP needs its own payment method; GP+PP shares the GP payment block.
            if selected_program == 'PP' and not cleaned_data.get('pp_payment_method'):
                self.add_error('pp_payment_method', 'This field is required.')
            if selected_program == 'PP':
                pp_rem = cleaned_data.get('pp_rem_amount') or Decimal('0')
                if pp_rem > 0 and not cleaned_data.get('rem_amount_due_date'):
                    self.add_error(
                        'rem_amount_due_date',
                        'Required when remaining amount is greater than 0.',
                    )

        if selected_program == 'GP':
            method = cleaned_data.get('payment_method')
            strip_payment_extras_for_method(cleaned_data, method)
            if method == 'CHEQUE' and not (cleaned_data.get('cheque_number') or '').strip():
                self.add_error('cheque_number', 'Cheque number is required for cheque payments.')
            rem = cleaned_data.get('rem_amount') or Decimal('0')
            if rem > 0 and not cleaned_data.get('rem_amount_due_date'):
                self.add_error(
                    'rem_amount_due_date',
                    'Required when remaining amount is greater than 0.',
                )
            # Coupon reduces payable before package floor check (same helpers as add payment / wizard).
            code = (cleaned_data.get('coupon_code') or '').strip()
            if code and cleaned_data.get('amount') not in (None, ''):
                from django.core.exceptions import ValidationError as DjangoValidationError
                from members.utils.coupons import apply_coupon_to_cleaned

                try:
                    coupon, discount, originals = apply_coupon_to_cleaned(cleaned_data)
                except DjangoValidationError as exc:
                    msg = exc.messages[0] if getattr(exc, 'messages', None) else str(exc)
                    self.add_error('coupon_code', msg)
                else:
                    self._resolved_coupon = coupon
                    self._coupon_discount = discount
                    self._coupon_originals = originals

        from members.utils.package_pricing import (
            assert_above_floor,
            package_floor_price,
            package_list_price,
        )

        if selected_program == 'GP' and cleaned_data.get('package') and not want_pp:
            pkg = cleaned_data['package']
            floor_msg = assert_above_floor(
                list_total=package_list_price(pkg),
                discount=cleaned_data.get('discount_amount'),
                floor=package_floor_price(pkg),
            )
            if floor_msg:
                self.add_error('discount_amount', floor_msg)
        elif want_pp and cleaned_data.get('pp_package'):
            pp = cleaned_data['pp_package']
            if selected_program == 'PP':
                # PP-only: no shared discount field — net = amount + rem.
                net = (cleaned_data.get('pp_amount') or Decimal('0')) + (
                    cleaned_data.get('pp_rem_amount') or Decimal('0')
                )
                floor_msg = assert_above_floor(
                    net_amount=net,
                    floor=package_floor_price(pp),
                )
                if floor_msg:
                    self.add_error('pp_amount', floor_msg)
            elif cleaned_data.get('package'):
                # Combined GP+PP invoice: floor is sum of both package bases.
                combined_list = (
                    package_list_price(cleaned_data['package']) + package_list_price(pp)
                )
                combined_floor = (
                    package_floor_price(cleaned_data['package']) + package_floor_price(pp)
                )
                floor_msg = assert_above_floor(
                    list_total=combined_list,
                    discount=cleaned_data.get('discount_amount'),
                    floor=combined_floor,
                )
                if floor_msg:
                    self.add_error('discount_amount', floor_msg)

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
        ).filter(Employee.trainer_q()).order_by('name')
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


class FreezeMembershipForm(forms.Form):
    """Freeze (pause) a membership for a planned period; end_date extends on unfreeze."""

    reason = forms.CharField(
        label='Reason',
        required=True,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'aria-describedby': 'freezeReasonHelp',
        }),
    )
    suspension_start_date = forms.DateField(
        label='Freeze start date',
        required=True,
        input_formats=['%Y-%m-%d', '%d-%m-%Y'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'class': 'form-control', 'type': 'date'},
        ),
        help_text='Today starts immediately; a future date schedules the freeze.',
    )
    suspension_end_date = forms.DateField(
        label='Planned unfreeze date',
        required=True,
        input_formats=['%Y-%m-%d', '%d-%m-%Y'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={'class': 'form-control', 'type': 'date'},
        ),
        help_text='Membership clock pauses until unfreeze (or this date as a plan).',
    )
    fee_amount = forms.DecimalField(
        label='Freeze charge (₹)',
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
    )
    generate_invoice = forms.BooleanField(
        label='Generate invoice for freeze charge',
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    also_block_device = forms.BooleanField(
        label='Also block door access',
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        help_text='Optional — separate from freeze. Marks the member blocked at the door in the app (live send to the reader stays off by default).',
    )
    payment_method = forms.ChoiceField(
        label='Payment method',
        required=False,
        choices=[
            ('CASH', 'Cash'),
            ('UPI', 'UPI'),
            ('CARD', 'Card'),
            ('BANK_TRANSFER', 'Bank Transfer'),
            ('OTHER', 'Other'),
        ],
        initial='CASH',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )

    def __init__(self, *args, membership=None, settings=None, **kwargs):
        from django.utils import timezone

        super().__init__(*args, **kwargs)
        self.membership = membership
        self.settings = settings
        today = timezone.localdate()
        if not self.is_bound:
            self.fields['suspension_start_date'].initial = today
        if settings:
            mn = int(settings.minimum_freeze_days or 1)
            mx = int(settings.maximum_freeze_days or 0)
            tip = f'Minimum {mn} day(s)'
            if mx > 0:
                tip += f'; maximum {mx} day(s)'
            self.fields['suspension_end_date'].help_text = tip + '.'
            default_fee = settings.default_freeze_fee
            if default_fee is not None and not self.is_bound:
                self.fields['fee_amount'].initial = default_fee
            if settings.require_freeze_fee:
                self.fields['fee_amount'].required = True
                self.fields['fee_amount'].help_text = 'Required by Membership Settings.'

    def clean(self):
        from django.utils import timezone

        cleaned = super().clean()
        settings = self.settings
        membership = self.membership
        start = cleaned.get('suspension_start_date')
        end = cleaned.get('suspension_end_date')
        today = timezone.localdate()

        if start and start < today:
            self.add_error('suspension_start_date', 'Start date cannot be in the past.')
        if start and end and end <= start:
            self.add_error('suspension_end_date', 'Unfreeze date must be after the freeze start.')
        if start and end and end > start:
            days = (end - start).days
            if settings:
                mn = int(settings.minimum_freeze_days or 1)
                mx = int(settings.maximum_freeze_days or 0)
                if days < mn:
                    self.add_error(
                        'suspension_end_date',
                        f'Freeze must be at least {mn} day(s).',
                    )
                if mx > 0 and days > mx:
                    self.add_error(
                        'suspension_end_date',
                        f'Freeze cannot exceed {mx} day(s).',
                    )

        fee = cleaned.get('fee_amount')
        if settings and settings.require_freeze_fee and (fee is None or fee <= 0):
            self.add_error('fee_amount', 'A freeze fee greater than 0 is required.')

        if settings and membership and settings.freeze_frequency:
            used = int(membership.freeze_count or 0)
            if membership.freeze_pending:
                used += 1
            if used >= int(settings.freeze_frequency):
                raise forms.ValidationError(
                    f'This membership has already been frozen '
                    f'{membership.freeze_count} time(s); policy allows '
                    f'{settings.freeze_frequency}.'
                )
        return cleaned


class UpgradeMembershipForm(forms.Form):
    """Upgrade an active membership to a different package with remaining-value credit."""

    package = forms.ModelChoiceField(
        queryset=MembershipPackage.objects.none(),
        label='Upgrade to package',
        required=True,
        # Radios are rendered by `_package_category_picker.html` (not this widget).
        widget=forms.Select(attrs={'class': 'd-none', 'id': 'id_upgrade_package', 'aria-hidden': 'true'}),
    )
    discount_amount = forms.DecimalField(
        label='Discount (₹)',
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        initial=0,
        help_text='Or use a coupon below — not both. Coupon replaces this value when applied.',
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0',
            'id': 'id_upgrade_discount',
        }),
    )
    coupon_code = forms.CharField(
        required=False,
        label='Coupon code',
        help_text='Optional. Discount is calculated from the upgrade package list price.',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. SUMMER25',
            'autocomplete': 'off',
            'id': 'id_upgrade_coupon',
        }),
    )
    surcharge_amount = forms.DecimalField(
        label='Surcharge (₹)',
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        initial=0,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0',
            'id': 'id_upgrade_surcharge',
        }),
    )
    grace_days = forms.IntegerField(
        label='Extra days after upgrade',
        required=False,
        min_value=0,
        initial=0,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '0',
            'step': '1',
            'id': 'id_upgrade_grace_days',
        }),
        help_text='Adds days to the new end date. Defaults from the selected package setting.',
    )
    amount_paid = forms.DecimalField(
        label='Amount paid now (₹)',
        required=True,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
    )
    rem_amount = forms.DecimalField(
        label='Remaining amount (₹)',
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
    )
    rem_amount_due_date = forms.DateField(
        label='Remaining due date',
        required=False,
        input_formats=['%Y-%m-%d', '%d-%m-%Y'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
    )
    payment_method = forms.ChoiceField(
        label='Payment method',
        required=True,
        choices=[
            ('CASH', 'Cash'),
            ('UPI', 'UPI'),
            ('CARD', 'Card'),
            ('ONLINE', 'Online'),
            ('WALLET', 'Wallet'),
            ('CHEQUE', 'Cheque'),
            ('BANK_TRANSFER', 'Bank Transfer'),
            ('OTHER', 'Other'),
        ],
        initial='CASH',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    payment_date = forms.DateField(
        label='Payment date',
        required=True,
        input_formats=['%Y-%m-%d', '%d-%m-%Y'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
    )
    invoice_date = forms.DateField(
        label='Invoice date',
        required=False,
        input_formats=['%Y-%m-%d', '%d-%m-%Y'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'class': 'form-control', 'type': 'date'}),
    )
    apply_taxes = forms.BooleanField(
        label='Apply taxes',
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    generate_invoice = forms.BooleanField(
        label='I want to make payment and generate invoice',
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )
    notes = forms.CharField(
        label='Comment',
        required=False,
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Comment'}),
    )

    def __init__(self, *args, membership=None, credit=None, member=None, user=None, **kwargs):
        from django.utils import timezone
        from .models import MembershipPackage
        from members.sale_profile import sale_profile_fields, member_sale_profile_initial
        from members.utils.gym_config import gym_config_allows

        super().__init__(*args, **kwargs)
        self.membership = membership
        self.credit = credit
        self.member = member or (membership.member if membership is not None else None)
        self.user = user
        self._resolved_coupon = None
        self._coupon_discount = None
        for name, field in sale_profile_fields().items():
            self.fields[name] = field
        today = timezone.localdate()
        prog = 'GP'
        if membership and (membership.program_type or '').strip():
            prog = membership.program_type.strip().upper()
        qs = (
            MembershipPackage.objects.filter(is_active=True, program_type=prog)
            .order_by('category', 'sort_order', 'name')
        )
        if membership and membership.package_id:
            qs = qs.exclude(pk=membership.package_id)
        self.fields['package'].queryset = qs
        self.fields['package'].label_from_instance = (
            lambda p: f'{p.name} ({p.get_duration_display_label()}) · ₹{p.rack_rate}'
        )
        if not self.is_bound:
            if self.member is not None:
                for key, value in member_sale_profile_initial(self.member).items():
                    if key in self.fields:
                        self.fields[key].initial = value
            self.fields['payment_date'].initial = today
            self.fields['invoice_date'].initial = today
        if not gym_config_allows(user, 'allow_back_date_invoice'):
            today_str = str(today)
            self.fields['payment_date'].widget.attrs['min'] = today_str
            self.fields['invoice_date'].widget.attrs['min'] = today_str
        else:
            self.fields['payment_date'].widget.attrs.pop('min', None)
            self.fields['invoice_date'].widget.attrs.pop('min', None)
        if not self.is_bound and qs.exists():
            first = qs.first()
            self.fields['grace_days'].initial = int(getattr(first, 'upgrade_grace_days', 0) or 0)
            if credit is not None:
                due = max(
                    Decimal('0.00'),
                    (first.rack_rate or Decimal('0')) - (credit or Decimal('0')),
                )
                self.fields['amount_paid'].initial = due

    def clean_package(self):
        package = self.cleaned_data.get('package')
        membership = self.membership
        if membership and package and membership.package_id == package.pk:
            raise forms.ValidationError('Choose a different package than the current one.')
        return package

    def clean(self):
        from decimal import Decimal

        cleaned = super().clean()
        rem = cleaned.get('rem_amount') or Decimal('0')
        if rem > 0 and not cleaned.get('rem_amount_due_date'):
            self.add_error('rem_amount_due_date', 'Required when remaining amount is greater than 0.')
        if cleaned.get('grace_days') is None:
            cleaned['grace_days'] = 0
        if cleaned.get('discount_amount') is None:
            cleaned['discount_amount'] = Decimal('0.00')
        if cleaned.get('surcharge_amount') is None:
            cleaned['surcharge_amount'] = Decimal('0.00')
        package = cleaned.get('package')
        code = (cleaned.get('coupon_code') or '').strip()
        if code and package is not None:
            from django.core.exceptions import ValidationError as DjangoValidationError
            from members.utils.coupons import apply_coupon_discount_only
            from members.utils.package_pricing import package_list_price

            try:
                coupon, discount = apply_coupon_discount_only(
                    cleaned, package_list_price(package)
                )
            except DjangoValidationError as exc:
                msg = exc.messages[0] if getattr(exc, 'messages', None) else str(exc)
                self.add_error('coupon_code', msg)
            else:
                self._resolved_coupon = coupon
                self._coupon_discount = discount
        if package is not None and not self.errors.get('coupon_code'):
            from members.utils.package_pricing import assert_above_floor, package_floor_price, package_list_price

            floor_msg = assert_above_floor(
                list_total=package_list_price(package),
                discount=cleaned.get('discount_amount'),
                floor=package_floor_price(package),
            )
            if floor_msg:
                self.add_error('discount_amount', floor_msg)
        return cleaned


class AddonDaysForm(forms.Form):
    """Complimentary add-on days/months on an existing membership (no payment)."""

    UNIT_CHOICES = [
        ('days', 'Days'),
        ('months', 'Months'),
    ]

    quantity = forms.IntegerField(
        label='Add on',
        min_value=1,
        required=True,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '1',
            'step': '1',
            'id': 'id_addon_quantity',
        }),
    )
    unit = forms.ChoiceField(
        label='Unit',
        choices=UNIT_CHOICES,
        initial='days',
        required=True,
        widget=forms.RadioSelect(attrs={'class': 'form-check-input'}),
    )
    remark = forms.CharField(
        label='Remark',
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Optional remark',
            'autocomplete': 'off',
        }),
    )


class TransferQuickMemberForm(forms.Form):
    """Minimal inline member create used from the Transfer Plan page."""

    name = forms.CharField(
        label='Full name',
        max_length=100,
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Who should receive this plan?',
            'autocomplete': 'name',
            'id': 'id_xfer_new_name',
        }),
    )
    phone = forms.CharField(
        label='Mobile number',
        max_length=20,
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '10-digit mobile',
            'inputmode': 'numeric',
            'autocomplete': 'tel',
            'id': 'id_xfer_new_phone',
        }),
        help_text='10-digit Indian mobile. Must be unique.',
    )
    gender = forms.ChoiceField(
        label='Gender',
        required=True,
        choices=[
            ('', '---------'),
            (Member.GENDER_MALE, 'Male'),
            (Member.GENDER_FEMALE, 'Female'),
            (Member.GENDER_OTHER, 'Other'),
            (Member.GENDER_PREFER_NOT, 'Prefer not to say'),
        ],
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_xfer_new_gender'}),
    )
    reg_no_series = forms.ChoiceField(
        label='Registration series',
        required=True,
        choices=MemberForm.REG_NO_SERIES_CHOICES,
        initial='A',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_xfer_new_series'}),
    )

    def clean_name(self):
        name = (self.cleaned_data.get('name') or '').strip()
        if not name:
            raise forms.ValidationError('Enter the new member’s name.')
        return name

    def clean_phone(self):
        from members.utils.phone import normalize_member_phone

        raw = self.cleaned_data.get('phone')
        try:
            phone = normalize_member_phone(raw)
        except Exception as exc:
            raise forms.ValidationError(str(exc) or 'Enter a valid mobile number.') from exc
        if not phone:
            raise forms.ValidationError('Mobile number is required.')
        if Member.objects.filter(phone=phone).exists():
            raise forms.ValidationError(
                'This phone is already used by another member. Search Transfer To instead.'
            )
        return phone


class TransferMembershipForm(forms.Form):
    """Form for transferring a membership from one member to another."""
    target_member = forms.ModelChoiceField(
        queryset=Member.objects.all(),
        label='Transfer To',
        required=True,
        widget=forms.Select(attrs={
            'class': 'form-select',
            'id': 'id_target_member',
        }),
        help_text='Pick an existing member, or use Add New Member below. Not allowed if they already have an overlapping active plan of the same type. Plans that were already transferred away do not count.'
    )
    trainer = forms.ModelChoiceField(
        queryset=Employee.objects.none(),
        label='Assigned trainer',
        required=False,
        empty_label='No trainer assigned',
        widget=forms.Select(attrs={
            'class': 'form-select',
            'id': 'id_transfer_trainer',
        }),
        help_text='Optional. Assigned to the destination membership period.',
    )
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
    fee_amount = forms.DecimalField(
        label='Transfer fee (₹)',
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        initial=0,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0',
            'id': 'id_transfer_fee_amount',
        }),
        help_text='Leave 0 for a free transfer. When set, records a Transfer fee payment on the destination period.',
    )
    payment_method = forms.ChoiceField(
        label='Payment method',
        required=False,
        choices=[
            ('CASH', 'Cash'),
            ('UPI', 'UPI'),
            ('CARD', 'Card'),
            ('BANK_TRANSFER', 'Bank Transfer'),
            ('ONLINE', 'Online'),
            ('WALLET', 'Wallet'),
            ('CHEQUE', 'Cheque'),
            ('OTHER', 'Other'),
        ],
        initial='CASH',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_transfer_payment_method'}),
    )
    apply_taxes = forms.BooleanField(
        label='Apply taxes (CGST / SGST)',
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_transfer_apply_taxes'}),
    )
    generate_invoice = forms.BooleanField(
        label='I want to make payment and generate invoice',
        required=False,
        initial=False,
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input', 'id': 'id_transfer_generate_invoice'}),
    )
    notes = forms.CharField(
        label='Comment',
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 2,
            'placeholder': 'Optional note for the transfer fee / ops',
        }),
    )

    def __init__(self, *args, source_member=None, source_membership=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.source_member = source_member
        self.source_membership = source_membership

        if source_member:
            self.fields['target_member'].queryset = Member.objects.exclude(pk=source_member.pk).order_by('name')

        self.fields['target_member'].label_from_instance = lambda obj: f"{obj.name} (Reg No: {obj.reg_no})"
        self.fields['trainer'].queryset = Employee.objects.filter(
            is_active=True,
        ).filter(Employee.trainer_q()).order_by('name')
        if source_membership is not None and not self.is_bound:
            source_trainer = (
                getattr(source_membership, 'trainer', None)
                or getattr(source_membership, 'assigned_trainer', None)
            )
            if source_trainer is not None:
                self.fields['trainer'].initial = source_trainer.pk

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        target_member = cleaned_data.get('target_member')
        fee = cleaned_data.get('fee_amount')
        if fee is None:
            cleaned_data['fee_amount'] = Decimal('0')
            fee = Decimal('0')

        if start_date and end_date:
            is_valid, error_msg = MemberMembership.validate_date_range(start_date, end_date)
            if not is_valid:
                self.add_error('end_date', error_msg)
            elif target_member and self.source_membership:
                conflict = MemberMembership.find_same_type_overlap(
                    member=target_member,
                    membership_type=self.source_membership.membership_type,
                    program_type=self.source_membership.program_type,
                    start_date=start_date,
                    end_date=end_date,
                    exclude_period_id=None
                )
                if conflict:
                    self.add_error(
                        'end_date',
                        f"Target member already has an overlapping {self.source_membership.get_program_type_display()} membership "
                        f"({conflict.start_date} to {conflict.end_date}). Please choose a non-overlapping date range.",
                    )

        if fee and fee > 0 and not cleaned_data.get('payment_method'):
            cleaned_data['payment_method'] = 'CASH'

        if cleaned_data.get('generate_invoice') and (not fee or fee <= 0):
            self.add_error(
                'fee_amount',
                'Enter a transfer fee greater than 0 to generate an invoice, or uncheck invoice.',
            )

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
    first_name = forms.CharField(
        max_length=50,
        label='First Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'First Name'}),
    )
    last_name = forms.CharField(
        max_length=50,
        label='Last Name',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Last Name'}),
    )
    phone = forms.CharField(
        required=True,
        max_length=20,
        label='Mobile Number',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Ex : 9988776655',
            'inputmode': 'numeric',
        }),
        help_text='Indian mobile. Saved as E.164 (+91…). Device PIN uses the 10 digits.',
    )
    email = forms.EmailField(
        required=False,
        label='Email Address',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'Ex : abc@gmail.com'}),
    )
    gender = forms.ChoiceField(
        required=True,
        choices=[('', '---------')] + list(Member.GENDER_CHOICES),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    dob = forms.DateField(
        required=True,
        label='Birth Date',
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    aadhaar_number = forms.CharField(
        required=False,
        max_length=12,
        label='Aadhaar number (optional)',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'inputmode': 'numeric',
            'maxlength': '12',
            'placeholder': '12-digit Aadhaar',
        }),
        help_text='Not required. Leave blank if unavailable.',
    )
    aadhaar_document = forms.FileField(
        required=False,
        label='Aadhaar document (optional)',
        widget=forms.ClearableFileInput(attrs={
            'class': 'form-control',
            'accept': '.jpg,.jpeg,.png,.pdf',
        }),
    )
    address = forms.CharField(
        required=False,
        label='Residential Address',
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 2,
            'placeholder': 'Type your Address here...',
        }),
    )
    emergency_contact_name = forms.CharField(
        required=False,
        label='Emergency Contact Name',
        max_length=100,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Name'}),
    )
    emergency_contact_number = forms.CharField(
        required=False,
        label='Emergency Contact Number',
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '0987654321'}),
    )
    marital_status = forms.ChoiceField(
        required=False,
        choices=[('', '---------')] + list(Member.MARITAL_CHOICES),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    anniversary_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
    )
    blood_group = forms.ChoiceField(
        required=False,
        label='Blood Group',
        choices=[('', '---------')] + list(Member.BLOOD_GROUP_CHOICES),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    is_vaccinated = forms.TypedChoiceField(
        required=False,
        label='Vaccination',
        choices=(('true', 'Yes'), ('false', 'No')),
        coerce=lambda v: True if v == 'true' else False if v == 'false' else None,
        empty_value=None,
        widget=forms.RadioSelect(),
        help_text='Uploading a document marks Yes automatically.',
    )
    has_aadhaar_card = forms.TypedChoiceField(
        required=False,
        label='Aadhaar Card',
        choices=(('true', 'Yes'), ('false', 'No')),
        coerce=lambda v: True if v == 'true' else False if v == 'false' else None,
        empty_value=None,
        widget=forms.RadioSelect(),
    )
    vaccination_document = forms.FileField(
        required=False,
        label='Vaccination document (optional)',
        widget=forms.ClearableFileInput(attrs={
            'class': 'form-control',
            'accept': '.jpg,.jpeg,.png,.pdf',
        }),
        help_text='jpg, jpeg, png, pdf — skip if not available',
    )
    gstin = forms.CharField(
        required=False,
        label='GSTIN No.',
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter GSTIN No.'}),
    )
    firm_name = forms.CharField(
        required=False,
        label='Firm Name',
        max_length=120,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    firm_employee_name = forms.CharField(
        required=False,
        label='Firm Employee Name',
        max_length=120,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    firm_address = forms.CharField(
        required=False,
        label='Firm Address',
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
    )
    reg_no_series = forms.ChoiceField(
        label='Registration Number Series',
        choices=REG_NO_SERIES_CHOICES,
        initial='A',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    referred_by = ReferrerChoiceField(
        label='Member Referral',
        queryset=Member.objects.none(),
        required=False,
        empty_label='--------- (optional)',
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_referred_by'}),
    )
    photo_data = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_photo_data'}),
    )
    clear_photo = forms.BooleanField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'id_clear_photo'}),
    )
    photo = forms.ImageField(
        required=False,
        label='Member photo',
        widget=forms.FileInput(attrs={
            'class': 'form-control',
            'accept': 'image/*',
            'id': 'id_photo',
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['referred_by'].queryset = Member.objects.order_by('name', 'reg_no')
        from django.conf import settings as dj_settings
        if not getattr(dj_settings, 'MEMBER_PHOTOS_ENABLED', False):
            for field_name in ('photo', 'photo_data', 'clear_photo'):
                self.fields.pop(field_name, None)

    def clean_phone(self):
        from members.utils.phone import normalize_member_phone

        raw = self.cleaned_data.get('phone')
        try:
            phone = normalize_member_phone(raw)
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc
        if not phone:
            raise forms.ValidationError('Mobile number is required.')
        if Member.objects.filter(phone=phone).exists():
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

    def clean(self):
        cleaned = super().clean()
        first = (cleaned.get('first_name') or '').strip()
        last = (cleaned.get('last_name') or '').strip()
        cleaned['name'] = f'{first} {last}'.strip()

        # Client ID / door PIN = 10-digit mobile (no separate field on the wizard).
        from members.utils.phone import terminal_pin

        try:
            cleaned['client_id'] = terminal_pin(cleaned.get('phone')) or ''
        except ValueError:
            cleaned['client_id'] = ''

        # Prefer explicit Yes/No; fall back to number/document when blank.
        if cleaned.get('has_aadhaar_card') is None:
            cleaned['has_aadhaar_card'] = bool(
                cleaned.get('aadhaar_number') or cleaned.get('aadhaar_document')
            )

        if cleaned.get('vaccination_document') and cleaned.get('is_vaccinated') is None:
            cleaned['is_vaccinated'] = True
        return cleaned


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
            'upgrade_grace_days',
            'is_active',
            'sort_order',
        ]
        labels = {
            'tax_rate_percent': 'GST rate (%)',
            'sort_order': 'Display order',
            'rack_rate': 'List / rack price (₹)',
            'base_rate': 'Minimum sell price (₹)',
            'session_limit': 'Session limit',
            'upgrade_grace_days': 'Extra days after upgrade',
        }
        help_texts = {
            'tax_rate_percent': (
                'Usually 18. When Apply taxes is checked on a sale, this rate is used '
                'and shown on the invoice as CGST + SGST (half each).'
            ),
            'sort_order': 'Position in lists and dropdowns. 1 = first, 2 = second, and so on.',
            'rack_rate': 'Printed / MRP / catalogue price — default amount when selling.',
            'base_rate': (
                'Hard floor: sales cannot charge less than this after discount '
                '(GymOWl Base Rate). Use ₹1 to allow deep discounts.'
            ),
            'session_limit': 'Optional cap on visits (leave blank for unlimited).',
            'upgrade_grace_days': (
                'Default extra access days added to the end date when a member upgrades '
                'into this package. Staff can change this on the upgrade form.'
            ),
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'program_type': forms.Select(attrs={'class': 'form-select'}),
            'duration_value': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'duration_unit': forms.Select(attrs={'class': 'form-select'}),
            'session_limit': forms.NumberInput(attrs={'class': 'form-control', 'min': 1}),
            'rack_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'base_rate': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'tax_rate_percent': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0',
            }),
            'upgrade_grace_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': '0',
                'step': '1',
            }),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'sort_order': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }


class MemberRegistrationPlanForm(forms.Form):
    PROGRAM_CHOICES = MemberForm.PROGRAM_CHOICES
    MEMBERSHIP_CHOICES = MemberForm.MEMBERSHIP_CHOICES
    field_order = [
        'program_selection',
        'package_category',
        'package',
        'membership_plan',
        'months_duration',
        'membership_start_date',
        'membership_end_date',
        'add_on_days',
        'trainer',
        'add_pp',
        'pp_package',
        'pp_plan',
        'pp_months_duration',
        'pp_start_date',
        'pp_end_date',
    ]
    program_selection = forms.ChoiceField(
        label='Programme type',
        choices=PROGRAM_CHOICES,
        initial='GP',
        widget=forms.HiddenInput(attrs={'id': 'id_program_selection'}),
        help_text='Set from the selected package.',
    )
    package_category = forms.ChoiceField(
        label='Plan category',
        required=False,
        choices=[('', 'All categories')] + list(MembershipPackage.CATEGORY_CHOICES),
        widget=forms.HiddenInput(attrs={'id': 'id_package_category'}),
    )
    package = forms.ModelChoiceField(
        label='Membership package',
        queryset=MembershipPackage.objects.none(),
        required=True,
        widget=forms.HiddenInput(attrs={'id': 'id_package'}),
        help_text='Duration and suggested price come from the package.',
    )
    # Kept for backward-compatible session/create pipeline; set from package in clean().
    membership_plan = forms.ChoiceField(
        label='Legacy plan label',
        choices=MEMBERSHIP_CHOICES,
        required=False,
        widget=forms.HiddenInput(),
    )
    # Package duration is authoritative; months kept only for session/create compat.
    months_duration = forms.IntegerField(
        required=False,
        min_value=1,
        widget=forms.HiddenInput(),
    )
    membership_start_date = forms.DateField(
        label='Start date',
        initial=date.today,
        input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={
                'class': 'form-control',
                'type': 'date',
                'autocomplete': 'off',
            },
        ),
        help_text='Use the calendar to pick any date, including past dates when back-dating is allowed.',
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
        help_text=(
            'Only for General Programme. Adds a second plan line on the same tax invoice '
            '(one Bill No for GP + PP).'
        ),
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
        required=False,
        min_value=1,
        widget=forms.HiddenInput(),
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
    trainer = forms.ModelChoiceField(
        label='Trainer',
        queryset=Employee.objects.none(),
        required=False,
        empty_label='--------- (optional)',
        widget=forms.Select(attrs={'class': 'form-select'}),
        help_text='Optional trainer for this membership period.',
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        # All active packages (GP + PP) — plan table tabs filter by category.
        active = MembershipPackage.objects.filter(is_active=True).order_by(
            'sort_order', 'name'
        )
        cat = None
        if self.data.get('package_category'):
            cat = self.data.get('package_category')
        elif self.initial.get('package_category'):
            cat = self.initial.get('package_category')
        if cat:
            active = active.filter(category=cat)
        self.fields['package'].queryset = active
        self.fields['pp_package'].queryset = MembershipPackage.objects.filter(
            is_active=True, program_type='PP'
        ).order_by('sort_order', 'name')
        self.fields['trainer'].queryset = Employee.objects.filter(
            is_active=True,
        ).filter(Employee.trainer_q()).order_by('name')
        self.fields['trainer'].widget = forms.HiddenInput(attrs={'id': 'id_trainer'})
        self.fields['membership_start_date'].widget = forms.HiddenInput(
            attrs={'id': 'id_membership_start_date'}
        )
        self.fields['membership_end_date'].widget = forms.HiddenInput(
            attrs={'id': 'id_membership_end_date'}
        )
        self.fields['add_on_days'].widget = forms.HiddenInput(
            attrs={'id': 'id_add_on_days', 'value': '0'}
        )
        self.fields['add_pp'].widget = forms.HiddenInput(attrs={'id': 'id_add_pp'})
        self.fields['pp_package'].widget = forms.HiddenInput(attrs={'id': 'id_pp_package'})
        self.fields['pp_start_date'].widget = forms.HiddenInput(attrs={'id': 'id_pp_start_date'})
        self.fields['pp_end_date'].widget = forms.HiddenInput(attrs={'id': 'id_pp_end_date'})
        from members.utils.gym_config import gym_config_allows
        # Keep native calendar picker usable. Never use readonly/max=today — that
        # blocks the date picker. When back-dating is off, only enforce min=today.
        allow_past_start = gym_config_allows(user, 'allow_change_package_start_date')
        start_attrs = self.fields['membership_start_date'].widget.attrs
        start_attrs.pop('readonly', None)
        start_attrs.pop('max', None)
        if not allow_past_start:
            start_attrs['min'] = str(date.today())
        else:
            start_attrs.pop('min', None)
        pp_attrs = self.fields['pp_start_date'].widget.attrs
        pp_attrs.pop('readonly', None)
        pp_attrs.pop('max', None)
        if not allow_past_start:
            pp_attrs['min'] = str(date.today())
        else:
            pp_attrs.pop('min', None)

    def clean(self):
        cleaned = super().clean()
        package = cleaned.get('package')
        start = cleaned.get('membership_start_date')
        add_on = cleaned.get('add_on_days') or 0

        # Programme type comes from the selected package (radio is a filter only).
        if package and package.program_type in ('GP', 'PP'):
            cleaned['program_selection'] = package.program_type
        program = cleaned.get('program_selection') or 'GP'

        if package:
            cleaned['membership_plan'] = package.legacy_plan_label()
            # Always recompute end from package when package+start present (authoritative)
            if start:
                cleaned['membership_end_date'] = package.compute_end_date(start, add_on_days=add_on)
            cleaned['package_id'] = package.pk
            # Rack = list / prefill; base = hard floor (GymOWl).
            cleaned['suggested_amount'] = package.rack_rate
            cleaned['suggested_floor'] = package.base_rate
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
                cleaned['add_pp'] = False
            pp_start = cleaned.get('pp_start_date') or start
            cleaned['pp_start_date'] = pp_start
            if pp_package and pp_start:
                cleaned['pp_plan'] = pp_package.legacy_plan_label()
                cleaned['pp_end_date'] = pp_package.compute_end_date(pp_start)
                cleaned['pp_package_id'] = pp_package.pk
                cleaned['suggested_pp_amount'] = pp_package.rack_rate
                cleaned['suggested_pp_floor'] = pp_package.base_rate
            elif program == 'PP' and not package:
                self.add_error('package', 'Select a Personal Training package.')
            elif cleaned.get('add_pp') and not pp_package:
                self.add_error('pp_package', 'Select a PP package or uncheck add PP.')

        return cleaned


class MemberRegistrationPaymentForm(forms.Form):
    PAYMENT_METHODS = PAYMENT_METHOD_CHOICES
    discount_amount = forms.DecimalField(
        label='Manual discount (₹)',
        required=False,
        min_value=0,
        max_digits=10,
        decimal_places=2,
        initial=0,
        help_text='Or use a coupon below — not both. Coupon replaces this value when applied.',
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'step': '0.01',
            'min': '0',
            'id': 'id_discount_amount',
        }),
    )
    coupon_code = forms.CharField(
        required=False,
        label='Coupon code',
        help_text='Optional. Replaces manual discount when valid.',
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g. SUMMER25',
            'autocomplete': 'off',
        }),
    )
    amount = forms.DecimalField(
        label='Amount paid today (₹)',
        required=False,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_amount', 'step': '0.01', 'min': '0'}),
    )
    rem_amount = forms.DecimalField(
        label='Remaining balance (₹)',
        required=False,
        max_digits=10,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'id': 'id_rem_amount', 'step': '0.01', 'min': '0'}),
        help_text='Auto-fills as payable minus amount paid.',
    )
    payment_method = forms.ChoiceField(
        choices=PAYMENT_METHODS,
        required=False,
        initial='OTHER',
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
    comments = forms.CharField(
        label='Comments',
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 2,
            'placeholder': 'Shown on invoice (e.g. AXIS QR)',
        }),
        help_text='Optional free text printed under Comments on the invoice.',
    )

    def __init__(self, *args, sale_list_total=None, sale_base_floor=None, apply_gst=None, user=None, **kwargs):
        self.sale_list_total = sale_list_total
        self.sale_base_floor = sale_base_floor
        self.user = user
        self._resolved_coupon = None
        self._coupon_discount = None
        self._coupon_originals = None
        super().__init__(*args, **kwargs)
        for name, field in payment_extra_fields(user=user).items():
            self.fields[name] = field
        # Gym Configuration → Apply GST is the default for new sales.
        if apply_gst is not None and 'apply_taxes' in self.fields and not self.is_bound:
            self.fields['apply_taxes'].initial = bool(apply_gst)

    def clean(self):
        cleaned = super().clean()
        method = cleaned.get('payment_method')
        strip_payment_extras_for_method(cleaned, method)
        if method in {'ONLINE', 'BANK_TRANSFER', 'CARD'} and not (cleaned.get('transaction_id') or '').strip():
            if cleaned.get('bank_name') and not cleaned.get('transaction_id'):
                self.add_error('transaction_id', 'Transaction ID is required for this payment method.')
        if method == 'CHEQUE' and not (cleaned.get('cheque_number') or '').strip():
            self.add_error('cheque_number', 'Cheque number is required for cheque payments.')
        if cleaned.get('apply_taxes') is None:
            from members.models import GymProfileSettings
            cleaned['apply_taxes'] = bool(GymProfileSettings.load().apply_gst)
        rem = cleaned.get('rem_amount') or Decimal('0')
        if rem > 0 and not cleaned.get('rem_amount_due_date'):
            self.add_error(
                'rem_amount_due_date',
                'Required when remaining amount is greater than 0.',
            )
        discount = cleaned.get('discount_amount') or Decimal('0')
        list_total = getattr(self, 'sale_list_total', None)
        if list_total is not None and discount > list_total:
            self.add_error('discount_amount', 'Discount cannot be more than the package price.')
        code = (cleaned.get('coupon_code') or '').strip()
        if code:
            from django.core.exceptions import ValidationError as DjangoValidationError
            from members.utils.coupons import apply_coupon_to_cleaned

            try:
                coupon, discount, originals = apply_coupon_to_cleaned(cleaned)
            except DjangoValidationError as exc:
                msg = exc.messages[0] if getattr(exc, 'messages', None) else str(exc)
                self.add_error('coupon_code', msg)
                return cleaned
            self._resolved_coupon = coupon
            self._coupon_discount = discount
            self._coupon_originals = originals
            discount = cleaned.get('discount_amount') or Decimal('0')

        floor = getattr(self, 'sale_base_floor', None)
        if floor is not None and list_total is not None:
            from members.utils.package_pricing import assert_above_floor

            floor_msg = assert_above_floor(
                list_total=list_total,
                discount=discount,
                floor=floor,
            )
            if floor_msg:
                self.add_error('discount_amount', floor_msg)
        return cleaned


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
    job_roles = forms.MultipleChoiceField(
        choices=Employee.JOB_ROLE_CHOICES,
        required=True,
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'shg-job-roles'}),
        label='Job roles',
        help_text='Select one or more roles for this staff member.',
    )

    class Meta:
        model = Employee
        fields = [
            'name', 'phone', 'email', 'activities',
            'gender', 'marital_status', 'date_of_birth', 'anniversary_date',
            'address',
            'emergency_contact_name', 'emergency_contact_phone',
            'joining_date',
            'employee_type',
            'shift1_in_time', 'shift1_out_time',
            'shift2_in_time', 'shift2_out_time',
            'photo', 'id_proof',
            'is_active', 'notes',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '10-digit mobile (also used as login password)',
                'inputmode': 'tel',
            }),
            'email': forms.EmailInput(attrs={
                'class': 'form-control',
                'placeholder': 'Login email (owner hands password = mobile)',
                'autocomplete': 'email',
            }),
            'activities': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'PT, Yoga, Zumba…'}),
            'gender': forms.RadioSelect(),
            'marital_status': forms.RadioSelect(),
            'date_of_birth': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'anniversary_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'emergency_contact_name': forms.TextInput(attrs={'class': 'form-control'}),
            'emergency_contact_phone': forms.TextInput(attrs={'class': 'form-control'}),
            'joining_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'employee_type': forms.Select(attrs={
                'class': 'form-select',
                'id': 'id_employee_type',
            }),
            'shift1_in_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'shift1_out_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'shift2_in_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'shift2_out_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # New staff: email + phone required so login can be created with mobile password.
        if not self.instance or not self.instance.pk:
            self.fields['email'].required = True
            self.fields['phone'].required = True
        if self.instance and self.instance.pk:
            self.fields['job_roles'].initial = self.instance.get_job_role_slugs()
        elif not self.is_bound:
            self.fields['job_roles'].initial = [Employee.JOB_GENERAL_TRAINER]
        self.fields['employee_type'].required = True
        self.fields['employee_type'].label = 'Employee type'

    def clean_job_roles(self):
        roles = self.cleaned_data.get('job_roles') or []
        return Employee.normalize_job_roles(roles)

    def clean_phone(self):
        raw = (self.cleaned_data.get('phone') or '').strip()
        if not raw:
            if self.fields['phone'].required:
                raise forms.ValidationError('Mobile number is required.')
            return ''
        from members.utils.phone import normalize_member_phone, terminal_pin
        try:
            terminal_pin(raw)  # validates 10-digit mobile
            e164 = normalize_member_phone(raw)
            return e164 or raw
        except ValueError as exc:
            raise forms.ValidationError(str(exc)) from exc

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if not email:
            if self.fields['email'].required:
                raise forms.ValidationError('Email is required for staff login.')
            return ''
        return email

    def clean(self):
        cleaned = super().clean()
        emp_type = cleaned.get('employee_type') or Employee.EMPLOYEE_TYPE_FULL_TIME

        s1_in = cleaned.get('shift1_in_time')
        s1_out = cleaned.get('shift1_out_time')
        # Shift Time: Shift 1 required. Full Time: shifts optional (defaults for attendance).
        if emp_type == Employee.EMPLOYEE_TYPE_SHIFT_TIME:
            if not s1_in:
                self.add_error('shift1_in_time', 'Shift 1 in time is required for Shift Time staff.')
            if not s1_out:
                self.add_error('shift1_out_time', 'Shift 1 out time is required for Shift Time staff.')
        elif (s1_in and not s1_out) or (s1_out and not s1_in):
            self.add_error('shift1_out_time', 'Provide both Shift 1 in and out times, or leave both blank.')
        if s1_in and s1_out and s1_in == s1_out:
            self.add_error('shift1_out_time', 'Shift 1 out time must differ from in time.')

        s2_in = cleaned.get('shift2_in_time')
        s2_out = cleaned.get('shift2_out_time')
        if (s2_in and not s2_out) or (s2_out and not s2_in):
            self.add_error('shift2_out_time', 'Provide both Shift 2 in and out times, or leave both blank.')
        if s2_in and s2_out and s2_in == s2_out:
            self.add_error('shift2_out_time', 'Shift 2 out time must differ from in time.')
        return cleaned

    def save(self, commit=True):
        emp = super().save(commit=False)
        emp.job_roles = self.cleaned_data.get('job_roles') or [Employee.JOB_GENERAL_TRAINER]
        emp.sync_job_roles_fields()
        if commit:
            emp.save()
            self.save_m2m()
        return emp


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


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ['expense_date', 'amount', 'category', 'description', 'payment_method', 'paid_to']
        widgets = {
            'expense_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'amount': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'payment_method': forms.Select(attrs={'class': 'form-select'}),
            'paid_to': forms.TextInput(attrs={'class': 'form-control'}),
        }

    def clean_amount(self):
        amount = self.cleaned_data.get('amount')
        if amount is not None and amount <= 0:
            raise forms.ValidationError('Amount must be greater than zero.')
        return amount


class CouponForm(forms.ModelForm):
    class Meta:
        model = Coupon
        fields = [
            'code',
            'description',
            'discount_type',
            'value',
            'max_redemptions',
            'valid_until',
            'status',
        ]
        widgets = {
            'code': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. SUMMER25',
                'autocomplete': 'off',
            }),
            'description': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Short description for staff',
            }),
            'discount_type': forms.Select(attrs={'class': 'form-select'}),
            'value': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'max_redemptions': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'valid_until': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'status': forms.Select(attrs={'class': 'form-select'}),
        }
        labels = {
            'code': 'Coupon code',
            'description': 'Description',
            'discount_type': 'Discount type',
            'value': 'Discount value',
            'max_redemptions': 'Number of coupons',
            'valid_until': 'Valid until',
            'status': 'Status',
        }
        help_texts = {
            'value': 'Flat amount in ₹, or percentage (0–100).',
            'max_redemptions': 'How many times this code can be used.',
        }

    def clean_code(self):
        from members.utils.coupons import normalize_coupon_code

        code = normalize_coupon_code(self.cleaned_data.get('code'))
        if not code:
            raise forms.ValidationError('Enter a coupon code.')
        qs = Coupon.objects.filter(code__iexact=code)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('A coupon with this code already exists.')
        return code

    def clean(self):
        cleaned = super().clean()
        dtype = cleaned.get('discount_type')
        value = cleaned.get('value')
        if value is not None and value <= 0:
            self.add_error('value', 'Discount value must be greater than zero.')
        if dtype == Coupon.DISCOUNT_PERCENTAGE and value is not None and value > 100:
            self.add_error('value', 'Percentage cannot exceed 100.')
        max_uses = cleaned.get('max_redemptions')
        if max_uses is not None and max_uses < 1:
            self.add_error('max_redemptions', 'Must allow at least one use.')
        return cleaned


_UNIT_CHOICES = (('cm', 'Centimetres'), ('inch', 'Inches'))
_CIRC_GROUPS = (
    ('thigh', ('left_thigh_cm', 'right_thigh_cm')),
    ('shoulder', ('shoulder_cm',)),
    ('bicep', ('left_bicep_cm', 'right_bicep_cm')),
    ('calf', ('left_calf_cm', 'right_calf_cm')),
    ('forearm', ('left_forearm_cm', 'right_forearm_cm')),
    ('chest', ('chest_cm',)),
    ('hip', ('hips_cm',)),
    ('waist', ('waist_cm',)),
    ('neck', ('neck_cm',)),
    ('back', ('back_cm',)),
)
_INCH_TO_CM = Decimal('2.54')


class MemberReportCardForm(forms.ModelForm):
    """Report card with In/Cm toggles; values saved in centimetres."""

    member = forms.ModelChoiceField(
        queryset=Member.objects.none(),
        widget=forms.Select(attrs={'class': 'form-select'}),
        label='Member',
    )
    bmi = forms.DecimalField(
        required=False,
        max_digits=5,
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
        help_text='Leave blank — we calculate BMI from height and weight.',
    )

    class Meta:
        model = MemberReportCard
        fields = [
            'member',
            'recorded_on',
            'age',
            'height_cm',
            'weight_kg',
            'skeletal_muscles',
            'body_fat_percent',
            'visceral_fat',
            'bmi',
            'left_thigh_cm',
            'right_thigh_cm',
            'shoulder_cm',
            'left_bicep_cm',
            'right_bicep_cm',
            'left_calf_cm',
            'right_calf_cm',
            'left_forearm_cm',
            'right_forearm_cm',
            'chest_cm',
            'hips_cm',
            'waist_cm',
            'neck_cm',
            'back_cm',
            'notes',
        ]
        widgets = {
            'recorded_on': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'age': forms.NumberInput(attrs={'class': 'form-control', 'min': 10, 'max': 100}),
            'height_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': '50'}),
            'weight_kg': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': '20'}),
            'skeletal_muscles': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'body_fat_percent': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'visceral_fat': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'left_thigh_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'right_thigh_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'shoulder_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'left_bicep_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'right_bicep_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'left_calf_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'right_calf_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'left_forearm_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'right_forearm_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'chest_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'hips_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'waist_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'neck_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'back_cm': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01', 'min': '0'}),
            'notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }
        labels = {
            'height_cm': 'Height (cm)',
            'weight_kg': 'Weight (kg)',
            'hips_cm': 'Glutes',
            'left_thigh_cm': 'Left thigh',
            'right_thigh_cm': 'Right thigh',
            'left_bicep_cm': 'Left biceps',
            'right_bicep_cm': 'Right biceps',
            'left_calf_cm': 'Left calf',
            'right_calf_cm': 'Right calf',
            'left_forearm_cm': 'Left forearm',
            'right_forearm_cm': 'Right forearm',
            'chest_cm': 'Chest',
            'waist_cm': 'Waist',
            'neck_cm': 'Neck',
            'back_cm': 'Back',
            'shoulder_cm': 'Shoulder',
            'body_fat_percent': 'Body fat %',
            'skeletal_muscles': 'Skeletal muscle',
            'visceral_fat': 'Visceral fat',
            'recorded_on': 'Measurement date',
            'notes': 'Notes (optional)',
        }

    def __init__(self, *args, member_fixed=None, **kwargs):
        from decimal import Decimal, ROUND_HALF_UP

        self._member_fixed = member_fixed
        super().__init__(*args, **kwargs)
        qs = Member.objects.order_by('name')
        self.fields['member'].queryset = qs
        self.fields['member'].label_from_instance = (
            lambda obj: f'{obj.name} ({obj.reg_no})'
        )
        if member_fixed is not None:
            self.fields['member'].initial = member_fixed.pk
            self.fields['member'].queryset = Member.objects.filter(pk=member_fixed.pk)
            self.fields['member'].disabled = True

        for group, _fields in _CIRC_GROUPS:
            self.fields[f'{group}_unit'] = forms.ChoiceField(
                choices=_UNIT_CHOICES,
                initial='cm',
                required=False,
                widget=forms.Select(attrs={'class': 'form-select form-select-sm'}),
                label='Unit',
            )

        # Prefill display values in inches if editing and unit was inch — default show cm
        if self.instance and self.instance.pk:
            for group, fields in _CIRC_GROUPS:
                unit_key = f'{group}_unit'
                if self.data.get(unit_key) == 'inch':
                    for fname in fields:
                        val = self.initial.get(fname, getattr(self.instance, fname, None))
                        if val is not None:
                            inches = (Decimal(str(val)) / _INCH_TO_CM).quantize(
                                Decimal('0.01'), rounding=ROUND_HALF_UP
                            )
                            self.initial[fname] = inches

    def clean(self):
        from decimal import Decimal, ROUND_HALF_UP

        cleaned = super().clean()
        if self._member_fixed is not None:
            cleaned['member'] = self._member_fixed

        for group, fields in _CIRC_GROUPS:
            unit = (cleaned.get(f'{group}_unit') or 'cm').lower()
            if unit == 'inch':
                for fname in fields:
                    val = cleaned.get(fname)
                    if val is None:
                        continue
                    cleaned[fname] = (Decimal(str(val)) * _INCH_TO_CM).quantize(
                        Decimal('0.01'), rounding=ROUND_HALF_UP
                    )

        height = cleaned.get('height_cm')
        weight = cleaned.get('weight_kg')
        bmi = cleaned.get('bmi')
        if bmi is None and height and weight:
            cleaned['bmi'] = MemberReportCard.compute_bmi(height, weight)
        elif bmi is None:
            self.add_error('bmi', 'Enter BMI, or fill in height and weight so we can calculate it.')

        return cleaned


class DeviceStaffForm(forms.ModelForm):
    """Staff Add/Edit for biometric terminals (no live hardware commands)."""

    class Meta:
        model = Device
        fields = ('serial_number', 'name', 'model', 'device_type', 'is_active')
        widgets = {
            'serial_number': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'Device serial no.', 'maxlength': 100}
            ),
            'name': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'Display name (e.g. Front door)'}
            ),
            'model': forms.TextInput(
                attrs={'class': 'form-control', 'placeholder': 'Optional model label'}
            ),
            'device_type': forms.Select(attrs={'class': 'form-select'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'serial_number': 'Serial No.',
            'name': 'Door device name',
            'model': 'Model',
            'device_type': 'Role (header P/S)',
            'is_active': 'Active',
        }
        help_texts = {
            'device_type': 'Used in the profile menu (Primary/Secondary). Leave blank to use list order.',
            'is_active': 'Inactive devices are hidden from the header status strip.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['device_type'].required = False
        self.fields['device_type'].choices = [('', '— Auto (list order) —')] + list(
            Device.ROLE_CHOICES
        )

    def clean_serial_number(self):
        serial = (self.cleaned_data.get('serial_number') or '').strip()
        if not serial:
            raise forms.ValidationError('Serial number is required.')
        qs = Device.objects.filter(serial_number__iexact=serial)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('A device with this serial already exists.')
        return serial
