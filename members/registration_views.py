"""Multi-step member registration wizard."""

from __future__ import annotations

from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from members.forms import (
    MemberRegistrationDeviceForm,
    MemberRegistrationPaymentForm,
    MemberRegistrationPersonalForm,
    MemberRegistrationPlanForm,
)
from members.enhanced_permissions import has_model_permission
from members.utils.member_create import create_member_from_cleaned_data
from members.utils.phone import terminal_pin

SESSION_KEY = 'member_registration'
STEPS = ('personal', 'plan', 'payment', 'device')
STEP_TITLES = {
    'personal': 'Personal information',
    'plan': 'Plan selection',
    'payment': 'Payment',
    'device': 'Device mapping',
}


def _session_data(request) -> dict:
    data = request.session.get(SESSION_KEY)
    if not isinstance(data, dict):
        data = {'step': 'personal', 'values': {}}
        request.session[SESSION_KEY] = data
    data.setdefault('step', 'personal')
    data.setdefault('values', {})
    return data


def _save_session(request, data: dict) -> None:
    request.session[SESSION_KEY] = data
    request.session.modified = True


def _clear_session(request) -> None:
    if SESSION_KEY in request.session:
        del request.session[SESSION_KEY]
        request.session.modified = True


def _serialize_value(value):
    if isinstance(value, date):
        return value.isoformat()
    if hasattr(value, 'pk'):
        return value.pk
    if value is None:
        return None
    # Decimal → str for JSON session safety
    from decimal import Decimal

    if isinstance(value, Decimal):
        return str(value)
    return value


def _merge_cleaned(values: dict, cleaned: dict) -> dict:
    out = dict(values)
    for key, val in cleaned.items():
        out[key] = _serialize_value(val)
    return out


def _preserve_posted_fields(values: dict, post, field_names) -> dict:
    """Keep typed values when staff hits Back (even if the step form is incomplete)."""
    out = dict(values)
    for name in field_names:
        if name in post:
            out[name] = post.get(name)
    return out



def _hydrate_cleaned(values: dict) -> dict:
    """Rebuild Python objects from session JSON for create_member_from_cleaned_data."""
    from decimal import Decimal, InvalidOperation

    from members.models import Member, MembershipPackage

    cleaned = dict(values)
    for date_key in (
        'dob',
        'anniversary_date',
        'membership_start_date',
        'membership_end_date',
        'pp_start_date',
        'pp_end_date',
        'invoice_date',
        'payment_date',
        'rem_amount_due_date',
    ):
        raw = cleaned.get(date_key)
        if isinstance(raw, str) and raw:
            cleaned[date_key] = date.fromisoformat(raw)
        elif not raw:
            cleaned[date_key] = None

    for money_key in (
        'amount',
        'rem_amount',
        'pp_amount',
        'pp_rem_amount',
        'suggested_amount',
        'suggested_pp_amount',
        'discount_amount',
    ):
        raw = cleaned.get(money_key)
        if raw in (None, ''):
            cleaned[money_key] = None
        else:
            try:
                cleaned[money_key] = Decimal(str(raw))
            except (InvalidOperation, TypeError):
                cleaned[money_key] = None

    ref_id = cleaned.get('referred_by')
    if ref_id:
        cleaned['referred_by'] = Member.objects.filter(pk=ref_id).first()
    else:
        cleaned['referred_by'] = None

    trainer_id = cleaned.get('trainer')
    if trainer_id:
        from members.models import Employee
        cleaned['trainer'] = Employee.objects.filter(pk=trainer_id).first()
    else:
        cleaned['trainer'] = None

    pkg_id = cleaned.get('package') or cleaned.get('package_id')
    cleaned['package'] = MembershipPackage.objects.filter(pk=pkg_id).first() if pkg_id else None
    cleaned['package_id'] = cleaned['package'].pk if cleaned['package'] else None

    pp_pkg_id = cleaned.get('pp_package') or cleaned.get('pp_package_id')
    cleaned['pp_package'] = (
        MembershipPackage.objects.filter(pk=pp_pkg_id).first() if pp_pkg_id else None
    )
    cleaned['pp_package_id'] = cleaned['pp_package'].pk if cleaned['pp_package'] else None
    return cleaned


@login_required
@require_http_methods(['GET', 'POST'])
def member_registration_wizard(request):
    if not has_model_permission(request.user, 'Member', 'add'):
        raise PermissionDenied('You do not have permission to add members.')

    if request.GET.get('reset') == '1':
        _clear_session(request)
        return redirect('members:member_add')

    data = _session_data(request)
    step = data.get('step') or 'personal'
    if step not in STEPS:
        step = 'personal'
        data['step'] = step
        _save_session(request, data)

    # Prefill personal from lead on first visit
    lead_id = request.GET.get('lead_id') or data.get('lead_id')
    if lead_id:
        data['lead_id'] = str(lead_id)
        _save_session(request, data)

    values = data.get('values') or {}
    form = None
    pin_preview = None
    sale_list_total = None

    if step == 'personal':
        # Include derived keys that may be restored from a previous attempt.
        personal_keys = list(MemberRegistrationPersonalForm.base_fields.keys()) + [
            'name', 'client_id', 'has_aadhaar_card',
        ]
        initial = {k: values.get(k) for k in personal_keys if k in values}
        if not initial and lead_id:
            try:
                from crm.models import Lead

                lead = Lead.objects.get(pk=lead_id)
                initial = {
                    'first_name': lead.first_name or '',
                    'last_name': lead.last_name or '',
                    'phone': lead.phone or '',
                    'email': lead.email or '',
                    'gender': {'M': 'male', 'F': 'female', 'O': 'other'}.get(lead.gender or '', ''),
                    'dob': lead.birth_date,
                    'address': lead.address or '',
                    'emergency_contact_name': lead.emergency_contact_person or '',
                    'emergency_contact_number': lead.emergency_contact_number or '',
                    'marital_status': lead.marital_status or '',
                    'anniversary_date': lead.anniversary_date,
                }
            except Exception:
                pass
        form = MemberRegistrationPersonalForm(
            request.POST or None,
            request.FILES or None,
            initial=initial if request.method == 'GET' else None,
        )
        if request.method == 'POST' and form.is_valid():
            # Files cannot live in session — stash to storage and keep paths.
            merged = _merge_cleaned(values, form.cleaned_data)
            for fkey in ('vaccination_document', 'aadhaar_document', 'photo'):
                uploaded = form.cleaned_data.get(fkey)
                if uploaded and hasattr(uploaded, 'read'):
                    from django.core.files.storage import default_storage
                    from django.core.files.base import ContentFile
                    path = default_storage.save(
                        f'members/pending/{fkey}_{request.user.pk}_{uploaded.name}',
                        ContentFile(uploaded.read()),
                    )
                    merged[fkey] = path
            # Webcam capture is a data URL — keep in session for final create.
            photo_data = (form.cleaned_data.get('photo_data') or '').strip()
            if photo_data:
                merged['photo_data'] = photo_data
            data['values'] = merged
            data['step'] = 'plan'
            _save_session(request, data)
            return redirect('members:member_add')

    elif step == 'plan':
        from datetime import date as _date

        initial = {k: values[k] for k in values if k in MemberRegistrationPlanForm.base_fields}
        # Default start dates to today when first landing on this step.
        if request.method == 'GET':
            today = _date.today().isoformat()
            initial.setdefault('membership_start_date', today)
            initial.setdefault('pp_start_date', today)
            initial.setdefault('add_on_days', 0)
        form = MemberRegistrationPlanForm(
            request.POST or None,
            initial=initial if request.method == 'GET' else None,
        )
        if request.method == 'POST':
            if request.POST.get('wizard_back'):
                data['values'] = _preserve_posted_fields(
                    values, request.POST, MemberRegistrationPlanForm.base_fields.keys()
                )
                data['step'] = 'personal'
                _save_session(request, data)
                return redirect('members:member_add')
            if form.is_valid():
                data['values'] = _merge_cleaned(values, form.cleaned_data)
                data['step'] = 'payment'
                _save_session(request, data)
                return redirect('members:member_add')

    elif step == 'payment':
        initial = {k: values[k] for k in values if k in MemberRegistrationPaymentForm.base_fields}
        from decimal import Decimal

        can_apply_discount = has_model_permission(request.user, 'PaymentHistory', 'discount')

        sale_list_total = Decimal(str(values.get('suggested_amount') or 0))
        if values.get('add_pp') or values.get('program_selection') == 'PP':
            sale_list_total += Decimal(str(values.get('suggested_pp_amount') or 0))
            if values.get('program_selection') == 'PP':
                sale_list_total = Decimal(str(values.get('suggested_amount') or values.get('suggested_pp_amount') or 0))
        form = MemberRegistrationPaymentForm(
            request.POST or None,
            initial=initial if request.method == 'GET' else None,
            sale_list_total=sale_list_total,
        )
        if request.method == 'POST':
            if request.POST.get('wizard_back'):
                data['values'] = _preserve_posted_fields(
                    values, request.POST, MemberRegistrationPaymentForm.base_fields.keys()
                )
                data['step'] = 'plan'
                _save_session(request, data)
                return redirect('members:member_add')
            if form.is_valid():
                merged = _merge_cleaned(values, form.cleaned_data)
                # Silently zero out discount/coupon if user lacks permission
                if not can_apply_discount:
                    merged['discount_amount'] = None
                    merged['coupon_code'] = ''
                # Stash raw split POST data — form.cleaned_data has no split rows
                split_count_raw = request.POST.get('split-count', '')
                if split_count_raw.isdigit() and int(split_count_raw) >= 2:
                    raw_splits: dict = {'split-count': split_count_raw}
                    for i in range(int(split_count_raw)):
                        for field in ('method', 'amount', 'ref'):
                            key = f'split-{i}-{field}'
                            if key in request.POST:
                                raw_splits[key] = request.POST[key]
                    data['raw_splits'] = raw_splits
                else:
                    data.pop('raw_splits', None)
                data['values'] = merged
                data['step'] = 'device'
                _save_session(request, data)
                return redirect('members:member_add')

    elif step == 'device':
        phone = values.get('phone')
        try:
            pin_preview = terminal_pin(phone) if phone else None
        except ValueError:
            pin_preview = None
        require_confirm = bool(pin_preview)
        form = MemberRegistrationDeviceForm(
            request.POST or None,
            phone=phone,
            require_confirm=require_confirm,
        )
        if request.method == 'POST':
            if request.POST.get('wizard_back'):
                data['values'] = _preserve_posted_fields(
                    values, request.POST, MemberRegistrationDeviceForm.base_fields.keys()
                )
                data['step'] = 'payment'
                _save_session(request, data)
                return redirect('members:member_add')
            if form.is_valid():
                confirm = bool(form.cleaned_data.get('confirm_device_mapping'))
                if pin_preview and not confirm:
                    form.add_error(
                        'confirm_device_mapping',
                        'Confirm the device PIN mapping to continue, or go back and clear the phone.',
                    )
                else:
                    try:
                        cleaned = _hydrate_cleaned(data['values'])
                        _member, redirect_url = create_member_from_cleaned_data(
                            request,
                            cleaned,
                            confirm_device_mapping=confirm and bool(pin_preview),
                            lead_id=data.get('lead_id'),
                            raw_splits=data.get('raw_splits'),
                        )
                        _clear_session(request)
                        return redirect(redirect_url or reverse('members:member_list'))
                    except ValueError as exc:
                        messages.error(request, str(exc))
                        data['step'] = 'plan'
                        _save_session(request, data)
                        return redirect('members:member_add')

    step_index = STEPS.index(step) + 1
    package_meta = {}
    if step == 'plan':
        import json
        from members.models import MembershipPackage

        package_meta = {
            str(p.pk): {
                'duration_value': p.duration_value,
                'duration_unit': p.duration_unit,
                'base_rate': str(p.base_rate),
                'program_type': p.program_type,
                'legacy_plan': p.legacy_plan_label(),
            }
            for p in MembershipPackage.objects.filter(is_active=True)
        }
        package_meta_json = json.dumps(package_meta)
    else:
        package_meta_json = '{}'

    # can_apply_discount is only computed on the payment step; default True on others
    # so superusers / admins always see the field.
    if step != 'payment':
        can_apply_discount = True

    can_split = (
        step == 'payment'
        and has_model_permission(request.user, 'PaymentHistory', 'split_payment')
    )
    return render(
        request,
        'members/member_registration_wizard.html',
        {
            'form': form,
            'step': step,
            'step_title': STEP_TITLES[step],
            'step_index': step_index,
            'step_count': len(STEPS),
            'steps': STEPS,
            'step_titles': STEP_TITLES,
            'values': values,
            'pin_preview': pin_preview,
            'phone_preview': values.get('phone'),
            'package_meta_json': package_meta_json,
            'sale_list_total': sale_list_total,
            'can_apply_discount': can_apply_discount,
            'can_split': can_split,
            'split_rows': [],
        },
    )
