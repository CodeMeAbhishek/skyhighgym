"""Load normalized GymOWl rows into SHG (idempotent via IdMap)."""

from __future__ import annotations

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from .id_map import IdMap
from .normalize import read_jsonl


def _dec(val) -> Decimal | None:
    if val is None or val == '':
        return None
    try:
        return Decimal(str(val))
    except (InvalidOperation, ValueError):
        return None


def _date(val):
    if not val:
        return None
    if hasattr(val, 'year'):
        return val
    raw = str(val)[:10]
    try:
        return datetime.strptime(raw, '%Y-%m-%d').date()
    except ValueError:
        return None


def _parse_duration(duration: str) -> tuple[int, str]:
    s = (duration or '').strip().lower()
    m = re.search(r'(\d+)\s*(day|days|week|weeks|month|months|yr|year|years)?', s)
    if not m:
        return 1, 'MONTHS'
    n = int(m.group(1))
    unit = (m.group(2) or 'months').lower()
    if unit.startswith('day'):
        return n, 'DAYS'
    if unit.startswith('week'):
        return n, 'WEEKS'
    return n, 'MONTHS'


def _split_name(name: str) -> tuple[str, str]:
    parts = (name or '').strip().split(None, 1)
    if not parts:
        return 'Unknown', ''
    if len(parts) == 1:
        return parts[0], ''
    return parts[0], parts[1]


def _ensure_lead_meta():
    from crm.bootstrap import ensure_crm_defaults
    from crm.models import LeadSource, LeadStatus

    ensure_crm_defaults()
    source = LeadSource.objects.filter(name='Walk-in').first() or LeadSource.objects.first()
    status_new = LeadStatus.objects.filter(name='New').first() or LeadStatus.objects.filter(is_final=False).first()
    status_closed = (
        LeadStatus.objects.filter(name='Closed').first()
        or LeadStatus.objects.filter(name='Converted').first()
        or LeadStatus.objects.filter(is_final=True).first()
    )
    return source, status_new, status_closed


def _score_from_lead_type(lead_type: str) -> str:
    s = (lead_type or '').strip().upper()
    if 'HOT' in s:
        return 'HOT'
    if 'COLD' in s:
        return 'COLD'
    if 'WARM' in s:
        return 'WARM'
    return 'WARM'


def _find_user_by_name(name: str):
    from django.contrib.auth import get_user_model

    name = (name or '').strip()
    if not name:
        return None
    User = get_user_model()
    u = User.objects.filter(first_name__iexact=name).first()
    if u:
        return u
    parts = name.split()
    if len(parts) >= 2:
        u = User.objects.filter(first_name__iexact=parts[0], last_name__iexact=parts[-1]).first()
        if u:
            return u
    return User.objects.filter(username__iexact=name.replace(' ', '').lower()).first()


# Follow-up types that are member lifecycle — must NOT create Enquiry leads
_NON_ENQUIRY_FOLLOWUP_TYPES = {
    'expired membership',
    'membership renewal',
    'birthday',
    'anniversary',
    'balance due',
    'absent member',
    'not attendant',
    'feedback',
    'trial',
}


def _import_user():
    from django.contrib.auth import get_user_model
    User = get_user_model()
    user = User.objects.filter(is_superuser=True).order_by('id').first()
    if user is None:
        user = User.objects.order_by('id').first()
    return user


def _bump_series() -> dict[str, str]:
    """Advance RegNoSeries / InvoiceSeries next_number past values already in DB."""
    from members.models import InvoiceSeries, RegNoSeries
    from members.utils.invoice_series import _seed_from_existing_payments, indian_fy_label, resolved_invoice_prefix
    from members.utils.reg_no_series import _seed_from_existing_members

    out: dict[str, str] = {}

    series_a, _ = RegNoSeries.objects.get_or_create(key='A', defaults={'next_number': 1})
    seeded_a = _seed_from_existing_members('A')
    target_a = max(int(series_a.next_number or 1), seeded_a + 1)
    if target_a != series_a.next_number:
        series_a.next_number = target_a
        series_a.save(update_fields=['next_number', 'updated_at'])
    out['reg_series'] = f'A:{series_a.next_number}'

    fy = indian_fy_label()
    prefix = resolved_invoice_prefix()
    inv_key = f'fy:{fy}'
    inv_series, _ = InvoiceSeries.objects.get_or_create(
        key=inv_key,
        defaults={'prefix': prefix, 'next_number': 1},
    )
    if inv_series.prefix != prefix:
        inv_series.prefix = prefix
    seeded_inv = _seed_from_existing_payments(fy)
    target_inv = max(int(inv_series.next_number or 1), seeded_inv + 1)
    if target_inv != inv_series.next_number or inv_series.prefix != prefix:
        inv_series.next_number = target_inv
        inv_series.save(update_fields=['prefix', 'next_number', 'updated_at'])
    out['invoice_series'] = f'{inv_key}:{inv_series.next_number}'
    return out


def import_run(run_dir: Path, *, dry_run: bool = True) -> dict:
    from members.models import (
        Expense,
        Member,
        MemberMembership,
        MembershipPackage,
        PaymentHistory,
    )
    from crm.models import Lead, LeadFollowUp

    idmap = IdMap.load(run_dir)
    counts = {
        'packages': 0, 'members': 0, 'memberships': 0, 'payments': 0,
        'leads': 0, 'follow_ups': 0, 'expenses': 0, 'skipped': 0,
        'enquiries': 0,
    }

    packages = read_jsonl(run_dir / 'normalized' / 'packages.jsonl')
    members = read_jsonl(run_dir / 'normalized' / 'members.jsonl')
    memberships = read_jsonl(run_dir / 'normalized' / 'memberships.jsonl')
    payments = read_jsonl(run_dir / 'normalized' / 'payments.jsonl')
    followups = read_jsonl(run_dir / 'normalized' / 'followups.jsonl')
    enquiries = read_jsonl(run_dir / 'normalized' / 'enquiries.jsonl')
    expenses = read_jsonl(run_dir / 'normalized' / 'expenses.jsonl')

    if dry_run:
        return {
            'dry_run': True,
            'would_import': {
                'packages': len(packages),
                'members': len(members),
                'memberships': len(memberships),
                'payments': len(payments),
                'enquiries': len(enquiries),
                'followups': len(followups),
                'expenses': len(expenses),
            },
            'idmap_loaded': bool((run_dir / 'maps' / 'gymowl_to_shg.json').is_file()),
        }

    actor = _import_user()
    if actor is None:
        raise RuntimeError('No auth.User available — create an admin login before import')

    with transaction.atomic():
        # Packages
        for row in packages:
            name = (row.get('name') or '').strip()
            if not name:
                continue
            if name in idmap.packages_by_name:
                counts['skipped'] += 1
                continue
            dur_v, dur_u = _parse_duration(row.get('duration') or '')
            rate = _dec(row.get('rack_rate')) or Decimal('0')
            pkg = MembershipPackage.objects.create(
                name=name[:100],
                category=row.get('category') or MembershipPackage.CATEGORY_GENERAL,
                duration_value=dur_v,
                duration_unit=dur_u,
                rack_rate=rate if rate > 0 else Decimal('1.00'),
                base_rate=rate if rate > 0 else Decimal('1.00'),
                program_type='PP' if (row.get('category') == 'PT') else 'GP',
                is_active=True,
            )
            idmap.packages_by_name[name] = pkg.pk
            idmap.packages[name] = pkg.pk
            idmap.record_join(kind='package', gymowl=name, shg=pkg.pk, via='name')
            counts['packages'] += 1

        # Members — Reg No via SHG series A; Client ID / Door PIN = 10-digit phone
        from members.models import DeviceUserMapping
        from members.utils.device_mapping import ensure_member_device_mapping
        from members.utils.phone import terminal_pin
        from members.utils.reg_no_series import allocate_reg_no

        for row in members:
            phone = (row.get('phone') or '').strip()
            gymowl_uid = (row.get('gymowl_user_id') or '').strip()
            try:
                pin = terminal_pin(phone) or ''
            except ValueError:
                pin = ''
            client_id = (row.get('gymowl_client_id') or '').strip() or pin
            if client_id:
                try:
                    client_id = terminal_pin(client_id) or client_id[:40]
                except ValueError:
                    client_id = client_id[:40]
            key = gymowl_uid or client_id or phone
            if key and key in idmap.members:
                counts['skipped'] += 1
                continue
            if phone and phone in idmap.members_by_phone:
                pk = idmap.members_by_phone[phone]
                if key:
                    idmap.members[key] = pk
                counts['skipped'] += 1
                continue
            if not phone and not client_id:
                idmap.quarantine_row(entity='member', reason='no_phone_or_client_id', row=row)
                counts['skipped'] += 1
                continue

            name = (row.get('name') or 'Unknown').strip() or 'Unknown'
            first, last = _split_name(name)
            reg = allocate_reg_no('A')

            member = Member(
                reg_no=reg,
                name=name[:100],
                first_name=first[:50],
                last_name=last[:50],
                phone=phone or None,
                email=(row.get('email') or None) or None,
                gender=row.get('gender') or None,
                dob=_date(row.get('dob')),
                client_id=(client_id or '')[:40],
            )
            member.save()
            if member.reg_no != reg:
                Member.all_objects.filter(pk=member.pk).update(reg_no=reg)
                member.reg_no = reg

            if pin:
                ensure_member_device_mapping(
                    member,
                    device_user_id=pin,
                    source=DeviceUserMapping.SOURCE_MIGRATION,
                    user=actor,
                )

            if key:
                idmap.members[key] = member.pk
            if phone:
                idmap.members_by_phone[phone] = member.pk
            if client_id:
                idmap.members_by_client_id[client_id] = member.pk
            idmap.record_join(kind='member', gymowl=key or reg, shg=member.pk, via='import')
            counts['members'] += 1

        # Memberships
        for row in memberships:
            phone = (row.get('phone') or '').strip()
            client_id = (row.get('gymowl_client_id') or '').strip()
            mid = (row.get('gymowl_membership_id') or '').strip()
            member_pk = None
            if phone and phone in idmap.members_by_phone:
                member_pk = idmap.members_by_phone[phone]
            elif client_id and client_id in idmap.members_by_client_id:
                member_pk = idmap.members_by_client_id[client_id]
            if not member_pk:
                idmap.quarantine_row(entity='membership', reason='no_member', row=row)
                continue
            plan_name = (row.get('plan_name') or '').strip() or 'Imported Plan'
            if plan_name not in idmap.packages_by_name:
                dur_v, dur_u = _parse_duration(row.get('duration') or '')
                paid = _dec(row.get('paid_amount')) or Decimal('1.00')
                pkg = MembershipPackage.objects.create(
                    name=plan_name[:100],
                    category=row.get('category') or _guess_cat(row.get('plan_type') or ''),
                    duration_value=dur_v,
                    duration_unit=dur_u,
                    rack_rate=paid,
                    base_rate=paid,
                    program_type='PP' if 'pt' in (row.get('plan_type') or '').lower() else 'GP',
                )
                idmap.packages_by_name[plan_name] = pkg.pk
                idmap.packages[plan_name] = pkg.pk
                counts['packages'] += 1
            pkg_pk = idmap.packages_by_name[plan_name]
            if mid and mid in idmap.memberships:
                counts['skipped'] += 1
                continue
            start = _date(row.get('start_date')) or timezone.localdate()
            end = _date(row.get('end_date')) or start
            plan_type = (row.get('plan_type') or '').lower()
            mtype = 'Personal Programme' if ('pt' in plan_type or 'personal' in plan_type) else 'Gym'
            addon = 0
            try:
                addon = int(re.search(r'(\d+)', str(row.get('addon_days') or '0')).group(1))
            except (AttributeError, ValueError, TypeError):
                addon = 0
            status_raw = (row.get('membership_status') or '').strip().lower()
            mm_status = MemberMembership.STATUS_EXPIRED if status_raw == 'past' else MemberMembership.STATUS_ACTIVE
            note = f"GymOWl membership {mid}".strip()
            if addon:
                note = f'{note}\nAdd-on days (imported): {addon}'.strip()
            mm = MemberMembership.all_objects.create(
                member_id=member_pk,
                package_id=pkg_pk,
                membership_type=mtype,
                plan='Custom',
                program_type='PP' if mtype.startswith('Personal') else 'GP',
                start_date=start,
                end_date=end,
                add_on_days=addon,
                status=mm_status,
                notes=note,
            )
            # Enrich member email/dob/gender from membership row when blank
            try:
                member_obj = Member.all_objects.get(pk=member_pk)
                m_fields = []
                email = (row.get('email') or '').strip()
                if email and not (member_obj.email or '').strip():
                    member_obj.email = email[:255]
                    m_fields.append('email')
                dob = _date(row.get('dob'))
                if dob and not member_obj.dob:
                    member_obj.dob = dob
                    m_fields.append('dob')
                gender = row.get('gender')
                if gender and not member_obj.gender:
                    member_obj.gender = gender
                    m_fields.append('gender')
                if m_fields:
                    member_obj.save(update_fields=m_fields)
            except Member.DoesNotExist:
                pass
            if mid:
                idmap.memberships[mid] = mm.pk
                idmap.record_join(kind='membership', gymowl=mid, shg=mm.pk, via='membership_id')
            counts['memberships'] += 1

        # Payments
        for row in payments:
            phone = (row.get('phone') or '').strip()
            client_id = (row.get('gymowl_client_id') or '').strip()
            inv = (row.get('invoice_number') or '').strip()
            member_pk = None
            if phone and phone in idmap.members_by_phone:
                member_pk = idmap.members_by_phone[phone]
            elif client_id and client_id in idmap.members_by_client_id:
                member_pk = idmap.members_by_client_id[client_id]
            if not member_pk:
                idmap.quarantine_row(entity='payment', reason='no_member', row=row)
                continue
            if inv and inv in idmap.payments_by_invoice:
                # Multi-plan / multi-row same Bill No → extra invoice line on existing payment
                try:
                    from members.models import PaymentInvoiceLine
                    pay_pk = idmap.payments_by_invoice[inv]
                    line_no = PaymentInvoiceLine.objects.filter(payment_id=pay_pk).count() + 1
                    PaymentInvoiceLine.objects.create(
                        payment_id=pay_pk,
                        line_no=line_no,
                        plan_name=(row.get('plan_name') or 'Plan')[:120],
                        amount=_dec(row.get('paid_amount') or row.get('invoice_amount')) or Decimal('0'),
                    )
                except Exception:
                    pass
                counts['skipped'] += 1
                continue
            amount = _dec(row.get('paid_amount') or row.get('invoice_amount')) or Decimal('0')
            sale = (row.get('sale_type') or '').strip().lower()
            mt = (row.get('membership_type') or '').lower()
            if 'upgrade' in sale:
                ptype = 'UPGRADE'
            elif 'resale' in sale:
                ptype = 'RESALE'
            elif 'transfer' in sale:
                ptype = 'TRANSFER'
            elif 'personal' in mt or mt in {'pp', 'pt'}:
                ptype = 'PP'
            else:
                ptype = 'GYM'
            note_parts = [f"GymOWl import {row.get('source') or ''}".strip()]
            if row.get('sale_type'):
                note_parts.append(f"Sale type: {row.get('sale_type')}")
            if row.get('closed_by'):
                note_parts.append(f"Closed by: {row.get('closed_by')}")
            if row.get('handle_by'):
                note_parts.append(f"Handle by: {row.get('handle_by')}")
            if row.get('trainer'):
                note_parts.append(f"Trainer: {row.get('trainer')}")
            pay = PaymentHistory(
                member_id=member_pk,
                amount=amount,
                rem_amount=_dec(row.get('balance')),
                payment_date=_date(row.get('payment_date')) or timezone.localdate(),
                invoice_date=_date(row.get('invoice_date')),
                payment_method=row.get('payment_mode') or '',
                payment_type=ptype,
                invoice_number=inv,
                cgst_amount=_dec(row.get('cgst')),
                sgst_amount=_dec(row.get('sgst')),
                discount_amount=_dec(row.get('discount')),
                generate_invoice=False,
                notes=' | '.join(p for p in note_parts if p),
            )
            pay.save()
            if inv:
                # Preserve invoice number if save cleared/replaced it
                if pay.invoice_number != inv:
                    PaymentHistory.all_objects.filter(pk=pay.pk).update(invoice_number=inv)
                    pay.invoice_number = inv
                idmap.payments_by_invoice[inv] = pay.pk
            gid = (row.get('gymowl_payment_id') or inv or str(pay.pk)).strip()
            idmap.payments[gid] = pay.pk
            idmap.record_join(kind='payment', gymowl=gid, shg=pay.pk, via='invoice' if inv else 'id')
            counts['payments'] += 1
            if inv:
                try:
                    from members.models import PaymentInvoiceLine
                    PaymentInvoiceLine.objects.create(
                        payment=pay,
                        line_no=1,
                        plan_name=(row.get('plan_name') or 'Plan')[:120],
                        amount=amount,
                    )
                except Exception:
                    pass

        # Real GymOWl enquiries → Lead (open/closed)
        source, status_new, status_closed = _ensure_lead_meta()
        gender_map = {'male': 'M', 'female': 'F', 'other': 'O'}
        for row in enquiries:
            eid = row.get('gymowl_enquiry_id')
            if eid and str(eid) in idmap.leads:
                counts['skipped'] += 1
                continue
            if eid and Lead.all_objects.filter(gymowl_enquiry_id=eid).exists():
                existing = Lead.all_objects.filter(gymowl_enquiry_id=eid).first()
                idmap.leads[str(eid)] = existing.pk
                phone = (row.get('phone') or '').strip()
                if phone:
                    idmap.leads_by_phone[phone] = existing.pk
                counts['skipped'] += 1
                continue
            if not source or not status_new:
                idmap.quarantine_row(entity='enquiry', reason='no_lead_meta', row=row)
                continue
            name = (row.get('name') or 'Enquiry').strip() or 'Enquiry'
            first, last = _split_name(name)
            phone = (row.get('phone') or '').strip()
            pipeline = (row.get('pipeline') or 'open').strip().lower()
            status = status_closed if pipeline == 'closed' and status_closed else status_new
            lead_type = (row.get('lead_type') or '').strip()
            g = gender_map.get((row.get('gender') or '').lower(), '')
            assignee = _find_user_by_name(row.get('handle_by') or '')
            lead = Lead(
                first_name=first[:50] or 'Unknown',
                last_name=last[:50],
                phone=phone[:15] if phone else '',
                source=source,
                status=status,
                notes=(row.get('remark') or '')[:5000],
                gym_services='Gym',
                lead_type=lead_type[:80],
                gender=g,
                assigned_to=assignee,
                gymowl_enquiry_id=eid,
                score_tier=_score_from_lead_type(lead_type),
            )
            if eid:
                lead.lead_id = str(eid)[:20]
            lead.save(skip_score_refresh=True)
            # Preserve GymOWl enquiry date for analytics / sort
            enq_date = _date(row.get('enquiry_date'))
            if enq_date:
                aware = timezone.make_aware(
                    datetime.combine(enq_date, datetime.min.time()),
                    timezone.get_current_timezone(),
                )
                Lead.all_objects.filter(pk=lead.pk).update(created_at=aware)
            if eid:
                idmap.leads[str(eid)] = lead.pk
                idmap.record_join(kind='enquiry', gymowl=str(eid), shg=lead.pk, via='enquiry_id')
            if phone:
                idmap.leads_by_phone[phone] = lead.pk
            counts['leads'] += 1
            counts['enquiries'] += 1

        # Follow-ups: only CRM "Enquiry" rows attach to leads.
        # Membership Renewal / Expired / Birthday etc. stay synthetic on dashboard — do NOT invent leads.
        for row in followups:
            fu_label = (row.get('follow_up_type') or '').strip().lower()
            if fu_label in _NON_ENQUIRY_FOLLOWUP_TYPES:
                counts['skipped'] += 1
                continue

            phone = (row.get('phone') or '').strip()
            name = (row.get('name') or 'Enquiry').strip() or 'Enquiry'
            first, last = _split_name(name)
            lead_pk = None
            if phone and phone in idmap.leads_by_phone:
                lead_pk = idmap.leads_by_phone[phone]
            if lead_pk is None and phone:
                existing = Lead.all_objects.filter(phone=phone).order_by('-gymowl_enquiry_id', '-id').first()
                if existing:
                    lead_pk = existing.pk
                    idmap.leads_by_phone[phone] = lead_pk
            if lead_pk is None:
                # Genuine enquiry-type follow-up without a lead — create open lead
                if not source or not status_new:
                    idmap.quarantine_row(entity='followup', reason='no_lead_meta', row=row)
                    continue
                lead = Lead.all_objects.create(
                    first_name=first[:50] or 'Unknown',
                    last_name=last[:50],
                    phone=phone[:15] if phone else '',
                    source=source,
                    status=status_new,
                    notes=(row.get('comment') or '')[:5000],
                    gym_services='Gym',
                    lead_type=(row.get('convertibility') or 'Enquiry')[:80],
                )
                lead_pk = lead.pk
                if phone:
                    idmap.leads_by_phone[phone] = lead_pk
                idmap.leads[str(lead_pk)] = lead_pk
                counts['leads'] += 1

            scheduled = None
            raw_sched = row.get('scheduled_at') or ''
            for fmt in (
                '%d %b, %Y %I:%M %p',
                '%d-%m-%Y %H:%M:%S',
                '%d-%m-%Y %H:%M',
                '%Y-%m-%d %H:%M:%S',
                '%Y-%m-%dT%H:%M',
            ):
                try:
                    scheduled = datetime.strptime(str(raw_sched).strip()[:32], fmt)
                    break
                except ValueError:
                    continue
            if scheduled is None:
                scheduled = timezone.now()
            if timezone.is_naive(scheduled):
                scheduled = timezone.make_aware(scheduled, timezone.get_current_timezone())

            conv = (row.get('convertibility') or 'UNKNOWN').upper()
            if conv not in {'HOT', 'WARM', 'COLD', 'UNKNOWN'}:
                conv = 'UNKNOWN'
            fu_type = (row.get('follow_up_type') or 'CALL').upper()
            if fu_type not in {'CALL', 'VISIT', 'WHATSAPP', 'EMAIL', 'OTHER'}:
                fu_type = 'OTHER'
            comment = (row.get('comment') or 'Imported follow-up').strip() or 'Imported follow-up'
            followed = (row.get('followed_on') or '').strip().upper()
            completed = bool(followed) and followed not in {'', 'PENDING', 'NONE', 'NULL'}
            fu = LeadFollowUp.objects.create(
                lead_id=lead_pk,
                scheduled_date=scheduled,
                follow_up_type=fu_type,
                convertibility=conv,
                notes=comment,
                completed=completed,
                created_by=actor,
            )
            idmap.follow_ups[str(fu.pk)] = fu.pk
            counts['follow_ups'] += 1

        # Expenses
        for row in expenses:
            amount = _dec(row.get('amount')) or Decimal('0')
            method = (row.get('payment_mode') or 'CASH').upper()
            if method not in {'CASH', 'CARD', 'UPI', 'BANK_TRANSFER'}:
                method = 'CASH'
            exp = Expense.objects.create(
                amount=amount,
                description=(row.get('description') or row.get('expense_type') or 'Expense')[:2000],
                expense_date=_date(row.get('expense_date')) or timezone.localdate(),
                payment_method=method,
                category='OTHER',
                paid_to=(row.get('staff_name') or '')[:200],
                created_by=actor,
            )
            idmap.expenses[str(exp.pk)] = exp.pk
            counts['expenses'] += 1

        series = _bump_series()
        idmap.save(run_dir)

    return {'dry_run': False, 'counts': counts, 'series': series, 'quarantine': len(idmap.quarantine)}


def _guess_cat(plan_type: str) -> str:
    s = (plan_type or '').lower()
    if 'pt' in s or 'personal' in s:
        return 'PT'
    return 'GENERAL_TRAINING'
