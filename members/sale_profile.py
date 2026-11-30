"""Shared member profile fields on Renew / Resale / Upgrade sale forms."""

from __future__ import annotations

from django import forms

from members.models import Member


SALE_PROFILE_FIELD_NAMES = (
    'phone',
    'email',
    'client_id',
    'emergency_contact_name',
    'emergency_contact_number',
    'aadhaar_number',
    'blood_group',
    'gstin',
    'firm_name',
    'firm_employee_name',
    'firm_address',
    'is_vaccinated',
    'has_aadhaar_card',
)


def sale_profile_fields() -> dict:
    """Optional GymOWl-style contact / firm / docs block for sale forms."""
    return {
        'phone': forms.CharField(
            label='Mobile Number',
            required=False,
            max_length=20,
            widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Mobile'}),
        ),
        'email': forms.EmailField(
            label='Email Address',
            required=False,
            widget=forms.EmailInput(attrs={'class': 'form-control'}),
        ),
        'client_id': forms.CharField(
            label='Client ID',
            required=False,
            max_length=40,
            widget=forms.TextInput(attrs={'class': 'form-control'}),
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
            label='Aadhar No.',
            required=False,
            max_length=12,
            widget=forms.TextInput(attrs={
                'class': 'form-control',
                'inputmode': 'numeric',
                'maxlength': '12',
                'placeholder': '12-digit Aadhaar',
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
        'is_vaccinated': forms.NullBooleanField(
            label='Vaccination',
            required=False,
            widget=forms.NullBooleanSelect(attrs={'class': 'form-select'}),
        ),
        'vaccination_document': forms.FileField(
            label='Vaccination document',
            required=False,
            widget=forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png,.pdf',
            }),
        ),
        'has_aadhaar_card': forms.NullBooleanField(
            label='Aadhaar Card',
            required=False,
            widget=forms.NullBooleanSelect(attrs={'class': 'form-select'}),
        ),
        'aadhaar_document': forms.FileField(
            label='Aadhaar document',
            required=False,
            widget=forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png,.pdf',
            }),
        ),
    }


def member_sale_profile_initial(member: Member) -> dict:
    """Prefill sale profile fields from a Member instance."""
    data = {}
    for name in SALE_PROFILE_FIELD_NAMES:
        data[name] = getattr(member, name, None) or ''
        if name in ('is_vaccinated', 'has_aadhaar_card'):
            data[name] = getattr(member, name, None)
    return data


def apply_member_sale_profile(member: Member, cleaned: dict, files=None) -> list[str]:
    """
    Persist sale-form profile fields onto the member.
    Returns list of updated field names (empty if nothing changed).
    """
    update_fields: list[str] = []
    for name in SALE_PROFILE_FIELD_NAMES:
        if name not in cleaned:
            continue
        value = cleaned.get(name)
        if name in ('is_vaccinated', 'has_aadhaar_card'):
            current = getattr(member, name, None)
            if value is None and current is None:
                continue
            if value != current:
                setattr(member, name, value)
                update_fields.append(name)
            continue
        new_val = (value or '').strip() if isinstance(value, str) else (value or '')
        current = getattr(member, name, '') or ''
        if isinstance(current, str):
            current = current.strip()
        if new_val != current:
            setattr(member, name, new_val)
            update_fields.append(name)

    files = files or {}
    vax_doc = files.get('vaccination_document')
    if vax_doc:
        member.vaccination_document = vax_doc
        update_fields.append('vaccination_document')
    aadhaar_doc = files.get('aadhaar_document')
    if aadhaar_doc:
        member.aadhaar_document = aadhaar_doc
        update_fields.append('aadhaar_document')

    if update_fields:
        member.save(update_fields=list(dict.fromkeys(update_fields)))
    return update_fields
