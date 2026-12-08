"""One-page member sale sheet (add member)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import can_new_member_sale, has_model_permission
from members.forms import (
    MemberRegistrationPaymentForm,
    MemberRegistrationPersonalForm,
    MemberRegistrationPlanForm,
)
from members.utils.member_create import create_member_from_cleaned_data

SESSION_KEY = 'member_registration'


def _clear_session(request) -> None:
    if SESSION_KEY in request.session:
        del request.session[SESSION_KEY]
        request.session.modified = True


def _preserve_posted_fields(values: dict, post, field_names) -> dict:
    """Keep typed values when staff hits Back (even if the step form is incomplete)."""
    out = dict(values)
    for name in field_names:
        if name in post:
            out[name] = post.get(name)
    return out


def _lead_initial(lead_id):
    try:
        from crm.models import Lead

        lead = Lead.objects.get(pk=lead_id)
    except Exception:
        return {}
    return {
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


def _package_meta_json() -> str:
    import json

    from members.models import MembershipPackage

    package_meta = {
        str(p.pk): {
            'duration_value': p.duration_value,
            'duration_unit': p.duration_unit,
            'rack_rate': str(p.rack_rate),
            'base_rate': str(p.base_rate),
            'program_type': p.program_type,
            'legacy_plan': p.legacy_plan_label(),
            'category': p.category,
            'name': p.name,
            'duration_label': p.get_duration_display_label(),
            'tax_rate_percent': str(p.tax_rate_percent or 0),
        }
        for p in MembershipPackage.objects.filter(is_active=True)
    }
    return json.dumps(package_meta)


def _sale_sheet_catalog(user=None):
    """Packages, trainers, modes, tax rates — all from models/settings (no hardcodes)."""
    from decimal import Decimal

    from members.forms import PAYMENT_METHOD_CHOICES
    from members.models import Employee, GymProfileSettings, MembershipPackage
    from members.utils.gym_config import gym_config_allows

    categories = list(MembershipPackage.CATEGORY_CHOICES)
    buckets = {key: [] for key, _label in categories}
    packages = list(
        MembershipPackage.objects.filter(is_active=True).order_by('sort_order', 'name', 'pk')
    )
    for pkg in packages:
        buckets.setdefault(pkg.category, []).append(pkg)
    # Only show category tabs that exist in CATEGORY_CHOICES (SSOT).
    plan_tabs = [
        {'key': key, 'label': label, 'packages': buckets.get(key, [])}
        for key, label in categories
    ]
    trainers = list(
        Employee.objects.filter(
            is_active=True,
        ).filter(Employee.trainer_q()).order_by('name')
    )
    payment_modes = [(value, label) for value, label in PAYMENT_METHOD_CHOICES if value]
    # Distinct GST rates configured on active packages (Tax & package admin).
    tax_rates = sorted(
        {
            Decimal(str(pkg.tax_rate_percent or 0))
            for pkg in packages
            if pkg.tax_rate_percent is not None
        }
    )
    gym = GymProfileSettings.load()
    return {
        'plan_tabs': plan_tabs,
        'sale_trainers': trainers,
        'payment_modes': payment_modes,
        'tax_rate_options': tax_rates,
        'apply_gst': bool(gym.apply_gst),
        'allow_referral': gym_config_allows(user, 'allow_referral'),
    }


def _mode_extras_json() -> str:
    """Which extra inputs each payment method needs. Same map the form clean() uses."""
    import json

    from members.forms import PAYMENT_METHOD_CHOICES, visible_payment_extra_fields

    return json.dumps({
        value: sorted(visible_payment_extra_fields(value))
        for value, _label in PAYMENT_METHOD_CHOICES
        if value
    })


def _raw_splits_from_post(post) -> dict | None:
    split_count_raw = post.get('split-count', '')
    if not str(split_count_raw).isdigit() or int(split_count_raw) < 2:
        return None
    raw_splits = {'split-count': split_count_raw}
    for i in range(int(split_count_raw)):
        for field in ('method', 'amount', 'ref'):
            key = f'split-{i}-{field}'
            if key in post:
                raw_splits[key] = post[key]
    return raw_splits


@login_required
@require_http_methods(['GET', 'POST'])
def member_registration_wizard(request):
    """Single sale sheet: identity, plan, payment, and device PIN on one POST."""
    if not has_model_permission(request.user, 'Member', 'add'):
        raise PermissionDenied('You do not have permission to add members.')
    if not has_model_permission(request.user, 'MemberMembership', 'add'):
        raise PermissionDenied('You do not have permission to add membership periods.')

    if request.GET.get('reset') == '1':
        _clear_session(request)
        return redirect('members:member_add')

    lead_id = (request.POST.get('lead_id') if request.method == 'POST' else None) or request.GET.get('lead_id') or ''
    personal_initial = _lead_initial(lead_id) if request.method == 'GET' and lead_id else None
    if request.method == 'GET':
        phone_q = (request.GET.get('phone') or '').strip()
        if phone_q:
            personal_initial = dict(personal_initial or {})
            try:
                from members.utils.phone import normalize_member_phone

                personal_initial['phone'] = normalize_member_phone(phone_q) or phone_q
            except ValueError:
                personal_initial['phone'] = phone_q
    today = date.today().isoformat()
    plan_initial = {
        'membership_start_date': today,
        'pp_start_date': today,
        'add_on_days': 0,
    } if request.method == 'GET' else None

    from members.models import GymProfileSettings

    gym_profile = GymProfileSettings.load()

    personal_form = MemberRegistrationPersonalForm(
        request.POST or None,
        request.FILES or None,
        initial=personal_initial,
    )
    from members.utils.gym_config import gym_config_allows
    if not gym_config_allows(request.user, 'allow_referral'):
        personal_form.fields.pop('referred_by', None)

    plan_form = MemberRegistrationPlanForm(
        request.POST or None,
        initial=plan_initial,
        user=request.user,
    )

    sale_list_total = Decimal('0')
    sale_base_floor = Decimal('0')
    if request.method == 'POST' and plan_form.is_valid():
        cd = plan_form.cleaned_data
        sale_list_total = Decimal(str(cd.get('suggested_amount') or 0))
        sale_base_floor = Decimal(str(cd.get('suggested_floor') or 0))
        if cd.get('program_selection') == 'PP':
            sale_list_total = Decimal(str(cd.get('suggested_amount') or cd.get('suggested_pp_amount') or 0))
            sale_base_floor = Decimal(str(cd.get('suggested_floor') or cd.get('suggested_pp_floor') or 0))
        elif cd.get('add_pp'):
            sale_list_total += Decimal(str(cd.get('suggested_pp_amount') or 0))
            sale_base_floor += Decimal(str(cd.get('suggested_pp_floor') or 0))

    can_apply_discount = has_model_permission(request.user, 'PaymentHistory', 'discount')
    payment_form = MemberRegistrationPaymentForm(
        request.POST or None,
        sale_list_total=sale_list_total,
        sale_base_floor=sale_base_floor,
        apply_gst=bool(gym_profile.apply_gst),
        user=request.user,
    )

    if request.method == 'POST':
        forms_ok = (
            personal_form.is_valid()
            and plan_form.is_valid()
            and payment_form.is_valid()
        )
        if forms_ok:
            cleaned = {}
            cleaned.update(personal_form.cleaned_data)
            cleaned.update(plan_form.cleaned_data)
            cleaned.update(payment_form.cleaned_data)
            if not can_apply_discount:
                from members.utils.coupons import revert_coupon_on_cleaned
                revert_coupon_on_cleaned(
                    cleaned, getattr(payment_form, '_coupon_originals', None)
                )
                payment_form._resolved_coupon = None
                payment_form._coupon_discount = None
                payment_form._coupon_originals = None
            try:
                # Push to readers runs inside create when auto_enroll_new_members is on.
                _member, redirect_url = create_member_from_cleaned_data(
                    request,
                    cleaned,
                    confirm_device_mapping=True,
                    lead_id=lead_id or None,
                    raw_splits=_raw_splits_from_post(request.POST),
                )
                _clear_session(request)
                return redirect(redirect_url or reverse('members:member_list'))
            except ValueError as exc:
                messages.error(request, str(exc))

    can_split = has_model_permission(request.user, 'PaymentHistory', 'split_payment')
    catalog = _sale_sheet_catalog(user=request.user)
    return render(
        request,
        'members/member_registration_wizard.html',
        {
            'form': personal_form,
            'personal_form': personal_form,
            'plan_form': plan_form,
            'payment_form': payment_form,
            'lead_id': lead_id,
            'mode_extras_json': _mode_extras_json(),
            'package_meta_json': _package_meta_json(),
            'sale_list_total': sale_list_total,
            'can_apply_discount': can_apply_discount,
            'can_split': can_split,
            'split_rows': [],
            **catalog,
        },
    )
