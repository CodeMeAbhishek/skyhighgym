"""Optional registration reissue fields on renew / upgrade / profile."""

from django import forms

from members.utils.reg_no_reassign import can_change_member_reg_no
from members.utils.reg_no_series import REG_NO_SERIES_FORM_CHOICES


def reg_reissue_field_names():
    return ('reissue_reg_no', 'reg_no_series', 'reissue_reg_reason')


def attach_reg_reissue_fields(form, *, user):
    """Add reissue fields when the user may change registration numbers."""
    if not can_change_member_reg_no(user):
        return
    form.fields['reissue_reg_no'] = forms.BooleanField(
        label='Issue new registration number',
        required=False,
        initial=False,
        widget=forms.CheckboxInput(
            attrs={'class': 'form-check-input', 'id': 'id_reissue_reg_no'},
        ),
        help_text='Leave unchecked to keep the current Reg No. Allocates the next number in the chosen series.',
    )
    form.fields['reg_no_series'] = forms.ChoiceField(
        label='Target registration series',
        choices=REG_NO_SERIES_FORM_CHOICES,
        required=False,
        initial='A',
        widget=forms.Select(
            attrs={'class': 'form-select', 'id': 'id_reg_no_series_reissue'},
        ),
    )
    form.fields['reissue_reg_reason'] = forms.CharField(
        label='Reason (optional)',
        required=False,
        max_length=255,
        widget=forms.TextInput(
            attrs={
                'class': 'form-control',
                'id': 'id_reissue_reg_reason',
                'placeholder': 'e.g. Moved to B series',
            },
        ),
    )


def validate_reg_reissue(form, cleaned_data, *, user):
    if not cleaned_data.get('reissue_reg_no'):
        cleaned_data['reissue_reg_no'] = False
        return cleaned_data
    if not can_change_member_reg_no(user):
        form.add_error(
            'reissue_reg_no',
            'You do not have permission to change registration numbers.',
        )
        return cleaned_data
    if not cleaned_data.get('reg_no_series'):
        form.add_error('reg_no_series', 'Select a target registration series.')
    return cleaned_data


class MemberRegReissueForm(forms.Form):
    """Profile action: reissue Reg No from target series only."""

    reg_no_series = forms.ChoiceField(
        label='Target registration series',
        choices=REG_NO_SERIES_FORM_CHOICES,
        required=True,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    reason = forms.CharField(
        label='Reason (optional)',
        required=False,
        max_length=255,
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )