"""Import Nilay + Vidhya Shreegod from a GymOWl profile extract into SHG.

Read-only GymOWl evidence lives in docs/audit/imports/shreegod_gymowl_extract.json
(or --file). Frees colliding SHG invoice SHGF/2026-27/304 (Ruchee promo) so Vidhya
can keep the GymOWl bill number. Does not write to GymOWl or send live enroll.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from members.models import (
    DeviceUserMapping,
    Member,
    MemberMembership,
    MembershipPackage,
    PaymentHistory,
)
from members.utils.device_mapping import ensure_member_device_mapping
from members.utils.invoice_lines import create_invoice_lines, line_spec_from_period
from members.utils.invoice_series import allocate_invoice_number
from members.utils.phone import normalize_member_phone, terminal_pin
from members.utils.reg_no_series import allocate_reg_no
from members.utils.scheduled_blocks import (
    schedule_block_for_membership,
    sync_payment_due_device_access,
)


def _money(val) -> Decimal:
    if val is None:
        return Decimal('0')
    if isinstance(val, Decimal):
        return val
    raw = re.sub(r'[^\d.\-]', '', str(val))
    return Decimal(raw or '0')


def _date(val) -> date | None:
    if not val:
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    text = str(val).strip()
    for fmt in ('%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%d %b, %Y', '%d %b %Y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # ISO datetime
    try:
        return datetime.fromisoformat(text.replace('Z', '+00:00')).date()
    except ValueError:
        return None


def _split_name(name: str) -> tuple[str, str]:
    parts = (name or '').strip().split(None, 1)
    if not parts:
        return '', ''
    if len(parts) == 1:
        return parts[0][:50], ''
    return parts[0][:50], parts[1][:50]


def _gst_halves(paid: Decimal) -> tuple[Decimal, Decimal]:
    """Mirror Samarth-style 5% tax-inclusive split on amount paid."""
    if paid <= 0:
        return Decimal('0'), Decimal('0')
    taxable = (paid / Decimal('1.05')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    half = ((paid - taxable) / Decimal('2')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return half, half


def _load_rows(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, list) or not data:
        raise CommandError(f'Expected a non-empty list in {path}')
    return data


class Command(BaseCommand):
    help = 'Import Nilay/Vidhya Shreegod GymOWl members (profile + membership + pending invoice).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--file',
            default='docs/audit/imports/shreegod_gymowl_extract.json',
        )
        parser.add_argument('--commit', action='store_true')

    def handle(self, *args, **options):
        path = Path(options['file'])
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.is_file():
            raise CommandError(f'Missing extract: {path}')

        rows = _load_rows(path)
        pkg = (
            MembershipPackage.objects.filter(
                name__iexact='GYM WORKOUT',
                duration_value=12,
                duration_unit__iexact='MONTHS',
                is_active=True,
            ).first()
            or MembershipPackage.objects.filter(pk=15).first()
        )
        if not pkg:
            raise CommandError('GYM WORKOUT 12 MONTHS package not found')

        commit = bool(options['commit'])
        results = []
        with transaction.atomic():
            # Free GymOWl bill 304 if a local promo currently owns it.
            collide = PaymentHistory.objects.filter(invoice_number='SHGF/2026-27/304').select_related('member').first()
            if collide and (collide.member.phone or '').endswith('9904369369'):
                new_inv = allocate_invoice_number()
                old = collide.invoice_number
                collide.invoice_number = new_inv
                collide.generate_invoice = False
                collide.notes = (
                    (collide.notes or '').rstrip()
                    + f'\n[import] Freed {old} for GymOWl Vidhya Shreegod; reassigned to {new_inv}'
                ).strip()
                collide.save(update_fields=['invoice_number', 'generate_invoice', 'notes'])
                self.stdout.write(
                    f'Reassigned Ruchee invoice {old} → {new_inv} (pk={collide.pk})'
                )

            for pack in rows:
                results.append(self._import_one(pack, pkg=pkg, dry=not commit))

            if not commit:
                self.stdout.write(self.style.WARNING('Dry-run — rolling back. Pass --commit to save.'))
                transaction.set_rollback(True)

        for r in results:
            self.stdout.write(json.dumps(r, default=str))
        if commit:
            self.stdout.write(self.style.SUCCESS(f'Imported {len(results)} member(s).'))

    def _import_one(self, pack: dict, *, pkg: MembershipPackage, dry: bool) -> dict:
        pending = pack.get('pending') or {}
        member_raw = pack.get('member') or {}
        interesting = pack.get('member_interesting') or {}
        payments = pack.get('payments') or []
        um = (pending.get('usermemberships') or [None])[0] or {}
        if payments and payments[0].get('usermemberships'):
            um = payments[0]['usermemberships'][0] or um

        name = (pending.get('name') or member_raw.get('name') or '').strip()
        mobile = pending.get('mobile') or interesting.get('mobile_number') or ''
        phone = normalize_member_phone(mobile)
        if not phone:
            raise CommandError(f'No phone for {name}')
        if Member.objects.filter(phone=phone).exists():
            existing = Member.objects.get(phone=phone)
            return {
                'skipped': True,
                'reason': 'phone_exists',
                'member_id': existing.pk,
                'reg_no': existing.reg_no,
                'name': existing.name,
                'phone': phone,
            }

        first, last = _split_name(name)
        gender_raw = str(member_raw.get('gender') or interesting.get('gender') or '')
        gender = Member.GENDER_FEMALE if gender_raw in ('2', 'f', 'female') else (
            Member.GENDER_MALE if gender_raw in ('1', 'm', 'male') else ''
        )
        dob = _date(member_raw.get('birth_date') or interesting.get('birth_date'))
        email = (member_raw.get('email') or interesting.get('email') or '').strip() or None
        address = (member_raw.get('address') or interesting.get('address') or '').strip()
        emergency = (
            member_raw.get('emergency_contact_number')
            or interesting.get('emergency_contact_number')
            or ''
        ).strip()
        pin = terminal_pin(phone) or ''

        invoice = (pending.get('invoice') or '').strip()
        if not invoice and payments:
            invoice = (payments[0].get('invoice_no') or '').strip()
        if not invoice:
            raise CommandError(f'No invoice for {name}')
        if PaymentHistory.objects.filter(invoice_number=invoice).exists():
            raise CommandError(f'Invoice {invoice} still taken — cannot import {name}')

        paid = _money(pending.get('paid') if pending.get('paid') is not None else (payments[0].get('paid') if payments else 0))
        balance = _money(pending.get('balance') if pending.get('balance') is not None else (payments[0].get('balance') if payments else 0))
        discount = _money(pending.get('discount') if pending.get('discount') is not None else (payments[0].get('discount') if payments else 0))
        due = _date(pending.get('due') or (payments[0].get('due_date') if payments else None))
        inv_date = _date(pending.get('invoice_date') or (payments[0].get('invoice_date') if payments else None))
        start = _date(um.get('start_date')) or date(2026, 12, 1)
        end = _date(um.get('end_date')) or date(2027, 11, 30)
        cgst, sgst = _gst_halves(paid)

        reg = allocate_reg_no('A')
        member = Member(
            reg_no=reg,
            name=name[:100],
            first_name=first,
            last_name=last,
            phone=phone,
            email=email,
            gender=gender or None,
            dob=dob,
            address=address,
            emergency_contact_number=emergency[:30],
            client_id=pin[:40],
        )
        member.save()
        if member.reg_no != reg:
            Member.objects.filter(pk=member.pk).update(reg_no=reg)
            member.reg_no = reg

        ensure_member_device_mapping(
            member,
            device_user_id=pin,
            source=DeviceUserMapping.SOURCE_MIGRATION,
        )

        period = MemberMembership.objects.create(
            member=member,
            package=pkg,
            membership_type='Gym',
            program_type='GP',
            plan='Custom',
            start_date=start,
            end_date=end,
            status=MemberMembership.STATUS_ACTIVE,
            notes=(
                f'GymOWl import membership {um.get("id") or pending.get("membership_id")}\n'
                f'GymOWl user_id={pending.get("user_id")}'
            ),
        )
        schedule_block_for_membership(period)

        pay = PaymentHistory(
            member=member,
            period=period,
            payment_date=inv_date or start,
            invoice_date=inv_date or start,
            amount=paid,
            rem_amount=balance,
            rem_amount_due_date=due,
            discount_amount=discount if discount else None,
            payment_type='GYM',
            payment_method='',
            apply_taxes=True,
            cgst_amount=cgst,
            sgst_amount=sgst,
            generate_invoice=False,
            invoice_number=invoice,
            notes=(
                f'GymOWl import pending member\n'
                f'GymOWl payment_id={pending.get("payment_id")} membership_id={um.get("id")}\n'
                f'Sale type: Fresh Payment | plan={um.get("plan_name") or pkg.name}'
            ),
        )
        pay.save()
        create_invoice_lines(
            pay,
            [line_spec_from_period(period=period, amount=paid, package=pkg)],
        )
        sync_payment_due_device_access(pay)

        return {
            'skipped': False,
            'dry_run': dry,
            'member_id': member.pk,
            'reg_no': member.reg_no,
            'name': member.name,
            'phone': member.phone,
            'period_id': period.pk,
            'payment_id': pay.pk,
            'invoice': invoice,
            'amount': str(paid),
            'rem': str(balance),
            'due': due.isoformat() if due else None,
        }
