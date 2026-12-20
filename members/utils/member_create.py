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
    """Allocate the next GymOWl-style ``PREFIX/YYYY-YY/N`` bill number."""
    from members.utils.invoice_series import allocate_invoice_number

    return allocate_invoice_number()


def allocate_reg_no(selected_series: str) -> str:
    """Generate the next registration number for the chosen series (never reuse)."""
    from members.utils.reg_no_series import allocate_reg_no as _allocate

    return _allocate(selected_series)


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
    raw_splits: Optional[dict] = None,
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

    first = (cleaned.get('first_name') or '').strip()
    last = (cleaned.get('last_name') or '').strip()
    name = (cleaned.get('name') or '').strip() or f'{first} {last}'.strip()
    member = Member(
        reg_no=next_reg_no,
        name=name,
        first_name=first,
        last_name=last,
        phone=cleaned.get('phone'),
        email=cleaned.get('email') or None,
        gender=cleaned.get('gender') or None,
        dob=cleaned.get('dob'),
        aadhaar_number=cleaned.get('aadhaar_number') or None,
        referred_by=cleaned.get('referred_by'),
        client_id='',  # set from phone below
        address=(cleaned.get('address') or '').strip(),
        emergency_contact_name=(cleaned.get('emergency_contact_name') or '').strip(),
        emergency_contact_number=(cleaned.get('emergency_contact_number') or '').strip(),
        marital_status=(cleaned.get('marital_status') or '').strip(),
        anniversary_date=cleaned.get('anniversary_date'),
        blood_group=(cleaned.get('blood_group') or '').strip(),
        is_vaccinated=cleaned.get('is_vaccinated'),
        has_aadhaar_card=cleaned.get('has_aadhaar_card'),
        gstin=(cleaned.get('gstin') or '').strip(),
        firm_name=(cleaned.get('firm_name') or '').strip(),
        firm_employee_name=(cleaned.get('firm_employee_name') or '').strip(),
        firm_address=(cleaned.get('firm_address') or '').strip(),
    )
    # Client ID = door PIN = 10-digit mobile (wizard no longer asks separately).
    explicit_client_id = (cleaned.get('client_id') or '').strip()
    if explicit_client_id:
        member.client_id = explicit_client_id
    else:
        try:
            member.client_id = terminal_pin(cleaned.get('phone')) or ''
        except ValueError:
            member.client_id = ''
    # Derive Aadhaar flag if caller omitted it (fields remain optional).
    if cleaned.get('has_aadhaar_card') is None:
        member.has_aadhaar_card = bool(cleaned.get('aadhaar_number') or cleaned.get('aadhaar_document'))
    # Vaccination: document implies Yes; otherwise leave None / staff choice as-is.
    if cleaned.get('is_vaccinated') is None and cleaned.get('vaccination_document'):
        member.is_vaccinated = True
    def _attach_stored_file(field_name, value):
        if not value:
            return
        if hasattr(value, 'read'):
            setattr(member, field_name, value)
            return
        if isinstance(value, str) and value:
            from django.core.files.storage import default_storage
            if default_storage.exists(value):
                setattr(member, field_name, value)

    _attach_stored_file('vaccination_document', cleaned.get('vaccination_document'))
    _attach_stored_file('aadhaar_document', cleaned.get('aadhaar_document'))
    _apply_member_email_verification(request, member)
    member.save()
    try:
        from members.profile_sections import sync_uploaded_files_to_document_slots
        sync_uploaded_files_to_document_slots(member, cleaned, getattr(request, 'user', None))
    except Exception:
        pass

    # Pending wizard uploads may be storage paths — open before photo helper.
    photo_val = cleaned.get('photo')
    if isinstance(photo_val, str) and photo_val:
        from django.core.files.storage import default_storage
        if default_storage.exists(photo_val):
            cleaned['photo'] = default_storage.open(photo_val)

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

    from decimal import Decimal

    from members.utils.invoice_lines import (
        create_invoice_lines,
        line_spec_from_period,
    )

    sale_line_specs: list[dict] = []
    primary_period = None
    primary_payment_type = 'GYM'
    combined_money = None
    gp_amount = cleaned.get('amount')
    gp_rem = cleaned.get('rem_amount') if cleaned.get('rem_amount') not in [None, ''] else 0
    pp_amount = None
    pp_rem = 0
    staff_comments = (cleaned.get('comments') or cleaned.get('notes') or '').strip()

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

        trainer = cleaned.get('trainer')
        if selected_program == 'GP':
            MemberMembership.all_objects.create(
                member=member,
                package=package if package and package.program_type == 'GP' else package,
                membership_type='Gym',
                program_type='GP',
                plan=plan,
                start_date=start_date,
                end_date=end_date,
                add_on_days=add_on_days,
                trainer=trainer,
                status=MemberMembership.STATUS_ACTIVE,
            )
            gp_period = member.memberships.filter(
                membership_type='Gym', start_date=start_date, end_date=end_date
            ).first()
            primary_period = gp_period
            primary_payment_type = 'GYM'
            combined_money = None
            if (
                selected_program == 'GP'
                and cleaned.get('add_pp')
                and gp_period
            ):
                from members.utils.combined_programme import combined_sale_money

                pp_pkg_for_money = cleaned.get('pp_package')
                if pp_pkg_for_money is None and cleaned.get('pp_package_id'):
                    pp_pkg_for_money = MembershipPackage.objects.filter(
                        pk=cleaned['pp_package_id']
                    ).first()
                combined_money = combined_sale_money(
                    gp_package=package,
                    pp_package=pp_pkg_for_money,
                    amount=gp_amount,
                    rem_amount=gp_rem,
                    pp_amount=cleaned.get('pp_amount'),
                    pp_rem_amount=cleaned.get('pp_rem_amount'),
                    discount=cleaned.get('discount_amount') or 0,
                )
                gp_amount = combined_money['gp_line']
                gp_rem = Decimal('0')
            if gp_amount not in [None, ''] and gp_period:
                sale_line_specs.append(
                    line_spec_from_period(
                        period=gp_period,
                        amount=gp_amount,
                        package=package,
                        line_no=1,
                    )
                )
        else:
            pp_membership = MemberMembership.all_objects.create(
                member=member,
                package=package,
                membership_type='Personal Programme',
                program_type='PP',
                plan=plan,
                start_date=start_date,
                end_date=end_date,
                add_on_days=add_on_days,
                trainer=trainer,
                status=MemberMembership.STATUS_ACTIVE,
            )
            primary_period = pp_membership
            primary_payment_type = 'PP'
            if gp_amount not in [None, '']:
                sale_line_specs.append(
                    line_spec_from_period(
                        period=pp_membership,
                        amount=gp_amount,
                        package=package,
                        line_no=1,
                    )
                )

    # Optional add-on PP when primary program is GP (same Bill No).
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
            pp_membership = MemberMembership.all_objects.create(
                member=member,
                package=pp_package,
                membership_type='Personal Programme',
                plan=pp_plan,
                program_type='PP',
                start_date=pp_start_date,
                end_date=pp_end_date,
                status=MemberMembership.STATUS_ACTIVE,
            )
            if combined_money is None:
                from members.utils.combined_programme import combined_sale_money

                combined_money = combined_sale_money(
                    gp_package=package,
                    pp_package=pp_package,
                    amount=cleaned.get('amount'),
                    rem_amount=cleaned.get('rem_amount'),
                    pp_amount=cleaned.get('pp_amount'),
                    pp_rem_amount=cleaned.get('pp_rem_amount'),
                    discount=cleaned.get('discount_amount') or 0,
                )
            pp_amount = combined_money['pp_line']
            pp_rem = Decimal('0')
            sale_line_specs.append(
                line_spec_from_period(
                    period=pp_membership,
                    amount=pp_amount,
                    package=pp_package,
                    line_no=len(sale_line_specs) + 1,
                )
            )

    # One PaymentHistory + N invoice lines (shared Bill No).
    if sale_line_specs:
        generate_invoice = cleaned.get('generate_invoice', True)
        if generate_invoice is None:
            generate_invoice = True
        if cleaned.get('add_pp') and selected_program == 'GP':
            from members.utils.combined_programme import combined_sale_money

            if 'combined_money' not in locals() or combined_money is None:
                combined_money = combined_sale_money(
                    gp_package=package,
                    pp_package=cleaned.get('pp_package'),
                    amount=cleaned.get('amount'),
                    rem_amount=cleaned.get('rem_amount'),
                    pp_amount=cleaned.get('pp_amount'),
                    pp_rem_amount=cleaned.get('pp_rem_amount'),
                    discount=cleaned.get('discount_amount') or 0,
                )
            charged = combined_money['paid']
            rem_total = combined_money['rem']
        else:
            charged = sum((Decimal(str(s['amount'])) for s in sale_line_specs), Decimal('0'))
            rem_total = Decimal(str(gp_rem or 0)) + Decimal(str(pp_rem or 0))
        pay_date = cleaned.get('payment_date') or timezone.now().date()
        invoice_date = cleaned.get('invoice_date') or pay_date
        notes = staff_comments
        payment = PaymentHistory(
            member=member,
            period=primary_period,
            payment_date=pay_date,
            invoice_date=invoice_date,
            amount=charged,
            rem_amount=rem_total,
            rem_amount_due_date=cleaned.get('rem_amount_due_date'),
            payment_type=primary_payment_type,
            payment_method=cleaned.get('payment_method') or 'CASH',
            transaction_id=cleaned.get('transaction_id') or '',
            bank_name=(cleaned.get('bank_name') or '').strip(),
            cheque_number=(cleaned.get('cheque_number') or '').strip(),
            approve_code=(cleaned.get('approve_code') or '').strip(),
            card_type=(cleaned.get('card_type') or '').strip(),
            upi_or_ref=(cleaned.get('upi_or_ref') or '').strip(),
            apply_taxes=False,
            generate_invoice=bool(generate_invoice),
            invoice_number=next_invoice_number() if generate_invoice else '',
            cgst_amount=None,
            sgst_amount=None,
            notes=notes,
            created_by=(
                request.user
                if getattr(request, 'user', None) is not None
                and getattr(request.user, 'is_authenticated', False)
                else None
            ),
        )
        manual_discount = cleaned.get('discount_amount')
        if manual_discount not in (None, ''):
            payment.discount_amount = Decimal(str(manual_discount))
        code = (cleaned.get('coupon_code') or '').strip()
        discount_raw = cleaned.get('discount_amount')
        if code and discount_raw not in (None, ''):
            from django.core.exceptions import ValidationError as DjangoValidationError
            from members.utils.coupons import get_usable_coupon, stamp_payment_coupon

            try:
                coupon = get_usable_coupon(code)
            except DjangoValidationError:
                coupon = None
            if coupon:
                stamp_payment_coupon(payment, coupon, Decimal(str(discount_raw)))
        payment.save()
        create_invoice_lines(payment, sale_line_specs)
        try:
            from members.utils.scheduled_blocks import sync_payment_due_device_access
            sync_payment_due_device_access(payment, requested_by=getattr(request, 'user', None))
        except Exception:
            pass

        # Save split-mode rows if submitted and user has permission.
        # raw_splits: stashed from session when the wizard POSTs splits on the
        # payment step but create runs on the device step (request.POST empty).
        split_post = raw_splits if raw_splits is not None else getattr(request, 'POST', None)
        if split_post is not None:
            from members.enhanced_permissions import has_model_permission
            from members.utils.payment_splits import parse_splits, save_splits, SplitValidationError
            user = getattr(request, 'user', None)
            if user is not None and has_model_permission(user, 'PaymentHistory', 'split_payment'):
                try:
                    splits = parse_splits(split_post, total=payment.amount)
                    if splits:
                        save_splits(payment, splits)
                except SplitValidationError:
                    pass

    if lead_id:
        try:
            from crm.models import Lead
            from crm.services.conversion import mark_lead_converted

            lead = Lead.objects.get(pk=lead_id)
            mark_lead_converted(lead=lead, member=member, user=request.user)
            messages.success(
                request,
                f'Lead converted to member {member.name} (Reg: {member.reg_no}) successfully!',
            )
        except Exception:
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

    # After the sale invoice: schedule expiry/due blocks and push to readers when
    # auto_enroll_new_members is on (no wait for Biometric → Push to reader).
    _first_membership = member.memberships.order_by('-start_date', '-pk').first()
    _sale_payment = (
        PaymentHistory.all_objects.filter(member=member, refers_to__isnull=True)
        .order_by('-pk')
        .first()
    )
    try:
        from members.utils.device_access import schedule_reader_sync_after_sale

        schedule_reader_sync_after_sale(
            member,
            membership=_first_membership,
            payment=_sale_payment,
            requested_by=getattr(request, 'user', None),
            detail='auto: new member sale — push to reader',
            enroll_mode='new',
        )
    except Exception:
        pass  # Never block member creation on device errors

    if confirm_device_mapping:
        from members.utils.device_mapping import member_reader_pin

        pin = member_reader_pin(member) or None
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
        PaymentHistory.all_objects.filter(member=member, refers_to__isnull=True)
        .order_by('-pk')
        .first()
    )
    try:
        from members.utils.member_notify import schedule_notify_after_sale

        schedule_notify_after_sale(
            member,
            kind='new',
            membership=_first_membership,
            payment=payment or _sale_payment,
        )
    except Exception:
        pass
    redirect_url = None
    if payment and member.phone:
        request.session['offer_invoice_whatsapp'] = True
        redirect_url = reverse('members:generate_invoice', args=[member.pk, payment.pk])
    else:
        redirect_url = reverse('members:member_detail', args=[member.pk])
    return member, redirect_url
