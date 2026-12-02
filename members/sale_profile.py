"""Shared member profile fields on Renew / Resale / Upgrade sale forms."""

from __future__ import annotations

from django import forms

from members.models import Member


# Fields shown on sale forms (client_id / has_aadhaar_card are derived, not asked).
SALE_PROFILE_FIELD_NAMES = (
    'phone',
    'email',
    'emergency_contact_name',
    'emergency_contact_number',
    'aadhaar_number',
    'blood_group',
    'gstin',
    'firm_name',
    'firm_employee_name',
    'firm_address',
    'is_vaccinated',
)


def sale_profile_fields() -> dict:
    """Optional contact / firm / docs block for sale forms (aligned with add-member)."""
    return {
        'phone': forms.CharField(
            label='Mobile Number',
            required=False,
            max_length=20,
            widget=forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Mobile',
                'inputmode': 'numeric',
            }),
            help_text='Door PIN / Client ID uses the 10-digit mobile.',
        ),
        'email': forms.EmailField(
            label='Email Address',
            required=False,
            widget=forms.EmailInput(attrs={'class': 'form-control'}),
        ),
        'emergency_contact_name': forms.CharField(
            label='Emergency Contact Name',
            required=False,
            max_length=100,
            widget=forms.TextInput(attrs={'class': 'form-control'}),
        ),
        'emergency_contact_number': forms.CharField(
            label='Emergency Contact Number',
            required=False,
            max_length=20,
            widget=forms.TextInput(attrs={'class': 'form-control'}),
        ),
        'aadhaar_number': forms.CharField(
            label='Aadhaar number (optional)',
            required=False,
            max_length=12,
            widget=forms.TextInput(attrs={
                'class': 'form-control',
                'inputmode': 'numeric',
                'maxlength': '12',
                'placeholder': '12-digit Aadhaar',
            }),
            help_text='Not required. Leave blank if unavailable.',
        ),
        'aadhaar_document': forms.FileField(
            label='Aadhaar document (optional)',
            required=False,
            widget=forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png,.pdf',
            }),
        ),
        'blood_group': forms.ChoiceField(
            label='Blood Group',
            required=False,
            choices=[('', '---------')] + list(Member.BLOOD_GROUP_CHOICES),
            widget=forms.Select(attrs={'class': 'form-select'}),
        ),
        'gstin': forms.CharField(
            label='GSTIN No.',
            required=False,
            max_length=20,
            widget=forms.TextInput(attrs={'class': 'form-control'}),
        ),
        'firm_name': forms.CharField(
            label='Firm Name',
            required=False,
            max_length=120,
            widget=forms.TextInput(attrs={'class': 'form-control'}),
        ),
        'firm_employee_name': forms.CharField(
            label='Firm Employee Name',
            required=False,
            max_length=120,
            widget=forms.TextInput(attrs={'class': 'form-control'}),
        ),
        'firm_address': forms.CharField(
            label='Firm Address',
            required=False,
            widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        ),
        'is_vaccinated': forms.TypedChoiceField(
            label='Vaccination status (optional)',
            required=False,
            choices=(('', 'Not recorded'), ('true', 'Yes'), ('false', 'No')),
            coerce=lambda v: True if v == 'true' else False if v == 'false' else None,
            empty_value=None,
            widget=forms.Select(attrs={'class': 'form-select'}),
            help_text='Not required. Uploading a document marks Yes automatically.',
        ),
        'vaccination_document': forms.FileField(
            label='Vaccination document (optional)',
            required=False,
            widget=forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png,.pdf',
            }),
            help_text='jpg, jpeg, png, pdf — skip if not available',
        ),
    }


def member_sale_profile_initial(member: Member) -> dict:
    """Prefill sale profile fields from a Member instance."""
    data = {}
    for name in SALE_PROFILE_FIELD_NAMES:
        if name == 'is_vaccinated':
            val = getattr(member, name, None)
            if val is True:
                data[name] = 'true'
            elif val is False:
                data[name] = 'false'
            else:
                data[name] = ''
            continue
        data[name] = getattr(member, name, None) or ''
    return data


def apply_member_sale_profile(member: Member, cleaned: dict, files=None) -> list[str]:
    """
    Persist sale-form profile fields onto the member.
    Returns list of updated field names (empty if nothing changed).
    """
    from members.utils.phone import normalize_member_phone, terminal_pin

    update_fields: list[str] = []
    files = files or {}

    for name in SALE_PROFILE_FIELD_NAMES:
        if name not in cleaned:
            continue
        value = cleaned.get(name)
        if name == 'phone' and value:
            try:
                value = normalize_member_phone(value) or value
            except ValueError:
                pass
        if name == 'is_vaccinated':
            current = getattr(member, name, None)
            if value is None and current is None:
                continue
            if value != current:
                setattr(member, name, value)
                update_fields.append(name)
            continue
        if name == 'aadhaar_number' and value:
            value = ''.join(c for c in str(value) if c.isdigit())
        new_val = (value or '').strip() if isinstance(value, str) else (value or '')
        current = getattr(member, name, '') or ''
        if isinstance(current, str):
            current = current.strip()
        if new_val != current:
            setattr(member, name, new_val)
            update_fields.append(name)

    vax_doc = files.get('vaccination_document') or cleaned.get('vaccination_document')
    if vax_doc and hasattr(vax_doc, 'read'):
        member.vaccination_document = vax_doc
        update_fields.append('vaccination_document')
        if member.is_vaccinated is None:
            member.is_vaccinated = True
            update_fields.append('is_vaccinated')

    aadhaar_doc = files.get('aadhaar_document') or cleaned.get('aadhaar_document')
    if aadhaar_doc and hasattr(aadhaar_doc, 'read'):
        member.aadhaar_document = aadhaar_doc
        update_fields.append('aadhaar_document')

    # Derive Client ID from phone (no separate field on sale forms).
    phone_for_pin = cleaned.get('phone') or member.phone
    try:
        pin = terminal_pin(phone_for_pin) or ''
    except ValueError:
        pin = ''
    if pin and pin != (member.client_id or ''):
        member.client_id = pin
        update_fields.append('client_id')

    # Aadhaar Yes/No implied by number or document.
    has_aadhaar = bool(getattr(member, 'aadhaar_number', None)) or bool(
        getattr(member, 'aadhaar_document', None)
    )
    if member.has_aadhaar_card != has_aadhaar:
        member.has_aadhaar_card = has_aadhaar
        update_fields.append('has_aadhaar_card')

    if update_fields:
        member.save(update_fields=list(dict.fromkeys(update_fields)))
    return update_fields
