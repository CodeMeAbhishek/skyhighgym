"""Shared new-member persistence used by the registration wizard (and create view)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Optional

from dateutil.relativedelta import relativedelta
from django.contrib import messages
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from members.models import DeviceUserMapping, Member, MemberMembership, MembershipPackage, PaymentHistory
from members.utils.device_mapping import ensure_member_device_mapping
from members.utils.phone import terminal_pin


def next_invoice_number() -> str:
    """Allocate a simple sequential invoice number: INV-000001."""
    from django.db.models import Max
    import re

    latest = (
        PaymentHistory.objects.exclude(invoice_number='')
        .exclude(invoice_number__isnull=True)
        .aggregate(m=Max('invoice_number'))
        .get('m')
    )
    n = 1
    if latest:
        match = re.search(r'(\d+)$', str(latest))
        if match:
            n = int(match.group(1)) + 1
    return f'INV-{n:06d}'


def allocate_reg_no(selected_series: str) -> str:
    """Generate the next registration number for the chosen series."""
    from django.db.models import IntegerField
    from django.db.models.functions import Cast, Length, Substr

    selected_series = selected_series or 'A'
    try:
        if selected_series == 'NUM':
            numeric_members = Member.objects.filter(reg_no__regex=r'^[0-9]+$')
            if numeric_members.exists():
                highest_member = numeric_members.annotate(
                    num_value=Cast('reg_no', IntegerField())
                ).order_by('-num_value').first()
                next_reg_no = str(int(highest_member.reg_no) + 1)
            else:
                next_reg_no = '1'
        elif selected_series == 'UQ':
            uq_members = Member.objects.filter(reg_no__iregex=r'^UQ-?[0-9]+$')
            if uq_members.exists():
                max_num = 0
                for member in uq_members:
                    num_str = member.reg_no.replace('UQ-', '').replace('UQ', '')
                    try:
                        num = int(num_str)
                        if num > max_num:
                            max_num = num
                    except ValueError:
                        continue
                next_reg_no = f'UQ-{max_num + 1}' if max_num else 'UQ-1'
            else:
                next_reg_no = 'UQ-1'
        else:
            prefix = selected_series
            series_members = Member.objects.filter(reg_no__regex=rf'^{prefix}[0-9]+$')
            if series_members.exists():
                highest_member = series_members.annotate(
                    num_value=Cast(Substr('reg_no', 2, Length('reg_no')), IntegerField())
                ).order_by('-num_value').first()
                numeric_part = int(highest_member.reg_no[1:]) + 1
                next_reg_no = f'{prefix}{numeric_part}'
            else:
                next_reg_no = f'{prefix}1'

        while Member.objects.filter(reg_no__iexact=next_reg_no).exists():
            if selected_series == 'NUM':
                next_reg_no = str(int(next_reg_no) + 1)
            elif selected_series == 'UQ':
                current_num = int(next_reg_no.replace('UQ-', '').replace('UQ', ''))
                next_reg_no = f'UQ-{current_num + 1}'
            else:
                current_num = int(next_reg_no[1:])
                next_reg_no = f'{selected_series}{current_num + 1}'
        return next_reg_no
    except Exception:
        from datetime import datetime
        import random

        timestamp = datetime.now().strftime('%m%d%H%M')
        if selected_series == 'NUM':
            next_reg_no = f'{timestamp}'
        elif selected_series == 'UQ':
            next_reg_no = f'UQ-{timestamp}'
        else:
            next_reg_no = f'{selected_series}{timestamp}'
        while Member.objects.filter(reg_no__iexact=next_reg_no).exists():
            random_suffix = random.randint(1, 99)
            if selected_series == 'NUM':
                next_reg_no = f'{timestamp}{random_suffix}'
            elif selected_series == 'UQ':
                next_reg_no = f'UQ-{timestamp}{random_suffix}'
            else:
                next_reg_no = f'{selected_series}{timestamp}{random_suffix}'
        return next_reg_no


def _end_date_for_plan(plan: str, start_date, months_duration: Optional[int]):
    if plan == '1 Day':
        return start_date + timedelta(days=1)
    if plan == 'Monthly':
        return start_date + relativedelta(months=1)
    if plan == 'Quarterly':
        return start_date + relativedelta(months=3)
    if plan == 'Annual':
        return start_date + relativedelta(months=12)
    if plan == 'Custom':
        return start_date + relativedelta(months=months_duration or 1)
    return start_date + relativedelta(months=1)


@transaction.atomic
def create_member_from_cleaned_data(
    request,
    cleaned: dict[str, Any],
    *,
    confirm_device_mapping: bool = False,
    lead_id: Optional[str] = None,
) -> tuple[Member, Optional[str]]:
    """
    Persist a new member, memberships, payments, and optional device mapping.

    Returns (member, redirect_url_or_None). Caller should add flash messages.
    Raises ValueError for membership overlap / validation failures.
    """
    from members.audit_utils import log_activity, log_audit
    from members.views import (
        _apply_member_email_verification,
        _apply_member_photo_from_form,
    )

    selected_series = cleaned.get('reg_no_series', 'A')
    next_reg_no = allocate_reg_no(selected_series)

    member = Member(
        reg_no=next_reg_no,
        name=cleaned.get('name') or '',
        phone=cleaned.get('phone'),
        email=cleaned.get('email') or None,
        gender=cleaned.get('gender') or None,
        dob=cleaned.get('dob'),
        aadhaar_number=cleaned.get('aadhaar_number') or None,
        referred_by=cleaned.get('referred_by'),
    )
    _apply_member_email_verification(request, member)
    member.save()

    # Photo helpers expect a form-like object with cleaned_data / files
    class _PhotoShim:
        cleaned_data = cleaned
        files = getattr(request, 'FILES', {})

    _apply_member_photo_from_form(request, _PhotoShim(), member)

    selected_program = cleaned.get('program_selection', 'GP')
    plan = cleaned.get('membership_plan', 'Monthly')
    start_date = cleaned.get('membership_start_date')
    months_duration = cleaned.get('months_duration') if plan == 'Custom' else None
    end_date = cleaned.get('membership_end_date')
    add_on_days = int(cleaned.get('add_on_days') or 0)
    package = cleaned.get('package')
    if package is None and cleaned.get('package_id'):
        package = MembershipPackage.objects.filter(pk=cleaned['package_id']).first()
    if package and start_date:
        plan = package.legacy_plan_label()
        end_date = package.compute_end_date(start_date, add_on_days=add_on_days)
    elif start_date and not end_date:
        end_date = _end_date_for_plan(plan, start_date, months_duration)

    def _create_payment(
        *,
        period,
        amount,
        rem_amount,
        payment_type,
        payment_method,
        transaction_id,
        payment_date,
        notes,
        package_for_tax=None,
    ):
        if amount in [None, '']:
            return
        cgst = sgst = None
        tax_pkg = package_for_tax or (period.package if period and getattr(period, 'package_id', None) else None)
        if tax_pkg:
            cgst, sgst = tax_pkg.tax_split(amount)
        PaymentHistory.objects.create(
            member=member,
            period=period,
            payment_date=payment_date,
            amount=amount,
            rem_amount=rem_amount if rem_amount not in [None, ''] else 0,
            payment_type=payment_type,
            payment_method=payment_method or 'CASH',
            transaction_id=transaction_id or '',
            invoice_number=next_invoice_number(),
            cgst_amount=cgst,
            sgst_amount=sgst,
            notes=notes,
        )

    # Primary membership from the single plan/date block (GP or PP).
    if start_date and end_date:
        is_valid, error_message = MemberMembership.validate_membership_overlap(
            member=member,
            membership_type='Gym' if selected_program == 'GP' else 'Personal Programme',
            program_type=selected_program,
            start_date=start_date,
            end_date=end_date,
        )
        if not is_valid:
            raise ValueError(error_message)

        if selected_program == 'GP':
            MemberMembership.objects.create(
                member=member,
                package=package if package and package.program_type == 'GP' else package,
                membership_type='Gym',
                program_type='GP',
                plan=plan,
                start_date=start_date,
                end_date=end_date,
                add_on_days=add_on_days,
                status=MemberMembership.STATUS_ACTIVE,
            )
            gp_period = member.memberships.filter(
                membership_type='Gym', start_date=start_date, end_date=end_date
            ).first()
            _create_payment(
                period=gp_period,
                amount=cleaned.get('amount'),
                rem_amount=cleaned.get('rem_amount'),
                payment_type='GYM',
                payment_method=cleaned.get('payment_method'),
                transaction_id=cleaned.get('transaction_id'),
                payment_date=timezone.now().date(),
                notes='Initial payment on member creation',
                package_for_tax=package,
            )
        else:
            # Personal Programme as the primary program — reuse the same plan fields.
            pp_membership = MemberMembership.objects.create(
                member=member,
                package=package,
                membership_type='Personal Programme',
                program_type='PP',
                plan=plan,
                start_date=start_date,
                end_date=end_date,
                add_on_days=add_on_days,
                status=MemberMembership.STATUS_ACTIVE,
            )
            _create_payment(
                period=pp_membership,
                amount=cleaned.get('amount'),
                rem_amount=cleaned.get('rem_amount'),
                payment_type='PP',
                payment_method=cleaned.get('payment_method'),
                transaction_id=cleaned.get('transaction_id'),
                payment_date=start_date,
                notes='Initial PP payment on member creation',
                package_for_tax=package,
            )

    # Optional add-on PP when primary program is GP.
    if selected_program == 'GP' and cleaned.get('add_pp'):
        pp_package = cleaned.get('pp_package')
        if pp_package is None and cleaned.get('pp_package_id'):
            pp_package = MembershipPackage.objects.filter(pk=cleaned['pp_package_id']).first()
        pp_plan = cleaned.get('pp_plan') or (pp_package.legacy_plan_label() if pp_package else None)
        pp_start_date = cleaned.get('pp_start_date')
        pp_end_date = cleaned.get('pp_end_date')
        pp_months_duration = cleaned.get('pp_months_duration') if pp_plan == 'Custom' else None
        if pp_package and pp_start_date:
            pp_end_date = pp_package.compute_end_date(pp_start_date)
            pp_plan = pp_package.legacy_plan_label()
        if pp_plan and pp_start_date:
            if not pp_end_date:
                pp_end_date = _end_date_for_plan(pp_plan, pp_start_date, pp_months_duration)
            is_valid, error_message = MemberMembership.validate_membership_overlap(
                member=member,
                membership_type='Personal Programme',
                program_type='PP',
                start_date=pp_start_date,
                end_date=pp_end_date,
            )
            if not is_valid:
                raise ValueError(error_message)
            pp_membership = MemberMembership.objects.create(
                member=member,
                package=pp_package,
                membership_type='Personal Programme',
                plan=pp_plan,
                program_type='PP',
                start_date=pp_start_date,
                end_date=pp_end_date,
                status=MemberMembership.STATUS_ACTIVE,
            )
            _create_payment(
                period=pp_membership,
                amount=cleaned.get('pp_amount'),
                rem_amount=cleaned.get('pp_rem_amount'),
                payment_type='PP',
                payment_method=cleaned.get('pp_payment_method'),
                transaction_id=cleaned.get('pp_transaction_id'),
                payment_date=pp_start_date,
                notes='Initial PP payment on member creation',
                package_for_tax=pp_package,
            )

    if lead_id:
        try:
            from crm.models import Lead, LeadConversion

            lead = Lead.objects.get(pk=lead_id)
            LeadConversion.objects.create(
                lead=lead,
                converted_to_member=member,
                conversion_value=0,
                conversion_date=timezone.now().date(),
                notes=f'Converted to member {member.name} (Reg: {member.reg_no})',
                created_by=request.user,
            )
            lead.converted_to_member = member
            lead.converted_at = timezone.now()
            lead.save()
            messages.success(
                request,
                f'Lead converted to member {member.name} (Reg: {member.reg_no}) successfully!',
            )
        except Exception as exc:
            messages.warning(
                request,
                'Member created successfully, but the linked lead could not be marked as converted. You can update the lead manually in CRM.',
            )

    log_audit(
        model_name='Member',
        object_id=member.pk,
        action='CREATE',
        after_data={
            'name': member.name,
            'phone': member.phone,
            'email': member.email,
            'gender': member.gender,
            'aadhaar_number': member.aadhaar_number,
            'reg_no': member.reg_no,
            'referred_by_id': member.referred_by_id,
            'referred_by_reg_no': member.referred_by.reg_no if member.referred_by_id else None,
        },
        user=request.user,
        request=request,
        reason='New member created via registration wizard',
    )
    log_activity(
        user=request.user,
        action='Member Added',
        description=(
            f'Added new member: {member.name} (Registration: {member.reg_no}, '
            f'Contact: {member.phone or "Not provided"})'
        ),
        request=request,
    )

    referrer = cleaned.get('referred_by') or member.referred_by
    if referrer:
        from members.models import MemberReferralReward
        from members.referral_utils import apply_referral_reward

        reward = apply_referral_reward(
            referred_member=member,
            referrer=referrer,
            user=request.user,
            request=request,
        )
        if reward and reward.status == MemberReferralReward.STATUS_APPLIED:
            messages.success(
                request,
                f'Referral bonus: extended {referrer.name} ({referrer.reg_no}) by 1 month.',
            )

    if confirm_device_mapping:
        try:
            pin = terminal_pin(member.phone)
        except ValueError:
            pin = None
        if pin:
            ensure_member_device_mapping(
                member,
                device_user_id=pin,
                source=DeviceUserMapping.SOURCE_REGISTRATION,
                user=getattr(request, 'user', None),
            )

    messages.success(
        request,
        f'Member {member.name} created successfully with registration number {member.reg_no}',
    )

    payment = (
        PaymentHistory.objects.filter(member=member, refers_to__isnull=True)
        .order_by('-pk')
        .first()
    )
    redirect_url = None
    if payment and member.phone:
        request.session['offer_invoice_whatsapp'] = True
        redirect_url = reverse('members:generate_invoice', args=[member.pk, payment.pk])
    else:
        redirect_url = reverse('members:member_detail', args=[member.pk])
    return member, redirect_url
