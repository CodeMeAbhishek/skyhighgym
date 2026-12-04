"""Import GymOWl members/memberships/payments missing since a cutover date.

Reads docs/audit/imports/gymowl_delta_since_YYYY-MM-DD.json (profile extracts).
Skips phones already complete for listed invoices. Frees SHG invoice collisions
when the GymOWl bill is on a different person (reassigns local bill to a new
number). Does not push biometric enroll. Does not write GymOWl.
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
    if paid <= 0:
        return Decimal('0'), Decimal('0')
    taxable = (paid / Decimal('1.05')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    half = ((paid - taxable) / Decimal('2')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return half, half


def _package_for_months(months: int) -> MembershipPackage:
    pkg = (
        MembershipPackage.objects.filter(
            name__iexact='GYM WORKOUT',
            duration_value=months,
            duration_unit__iexact='MONTHS',
            is_active=True,
        ).first()
    )
    if not pkg:
        raise CommandError(f'No GYM WORKOUT {months} MONTHS package')
    return pkg


def _months_from_um(um: dict, active_row: dict | None) -> int:
    dur = um.get('duration')
    if isinstance(dur, int) and dur > 0:
        return dur
    text = str((active_row or {}).get('duration') or um.get('duration') or '')
    m = re.search(r'(\d+)', text)
    if m:
        return int(m.group(1))
    start = _date(um.get('start_date') or (active_row or {}).get('start_date'))
    end = _date(um.get('end_date') or (active_row or {}).get('end_date'))
    if start and end:
        return max(1, round((end - start).days / 30))
    return 1


class Command(BaseCommand):
    help = 'Import GymOWl delta members/payments from a profile JSON extract.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--file',
            default='docs/audit/imports/gymowl_delta_since_2026-11-28.json',
        )
        parser.add_argument(
            '--skip-mobile',
            action='append',
            default=[],
            help='10-digit mobile to skip (repeatable). Default skips SHGTESTPAY.',
        )
        parser.add_argument('--commit', action='store_true')

    def handle(self, *args, **options):
        path = Path(options['file'])
        if not path.is_absolute():
            path = Path.cwd() / path
        if not path.is_file():
            raise CommandError(f'Missing extract: {path}')

        rows = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(rows, list):
            raise CommandError('Extract must be a JSON list')

        skip = {re.sub(r'\D', '', s)[-10:] for s in (options['skip_mobile'] or [])}
        skip.add('9000000099')  # SHGTESTPAY audit

        commit = bool(options['commit'])
        results = []
        with transaction.atomic():
            for pack in rows:
                mobile = (
                    (pack.get('member') or {}).get('mobile_number')
                    or (pack.get('member') or {}).get('mobile_no')
                    or ''
                )
                digits = re.sub(r'\D', '', str(mobile))[-10:]
                if digits in skip:
                    results.append({'skipped': True, 'reason': 'skip_mobile', 'name': pack.get('name'), 'mobile': digits})
                    continue
                results.append(self._import_pack(pack))

            if not commit:
                self.stdout.write(self.style.WARNING('Dry-run — rolling back. Pass --commit to save.'))
                transaction.set_rollback(True)

        for r in results:
            self.stdout.write(json.dumps(r, default=str))
        if commit:
            self.stdout.write(self.style.SUCCESS(f'Done ({len(results)} packs).'))

    def _free_invoice_if_needed(self, invoice: str, phone: str) -> str:
        """Ensure invoice is free for this phone; reassign foreign owner if needed."""
        if not invoice:
            return invoice
        existing = (
            PaymentHistory.objects.filter(invoice_number=invoice)
            .select_related('member')
            .first()
        )
        if not existing:
            return invoice
        owner_phone = re.sub(r'\D', '', existing.member.phone or '')[-10:]
        want = re.sub(r'\D', '', phone or '')[-10:]
        if owner_phone == want:
            return invoice
        # Historical import collision on a reused GymOWl number — keep local
        # history intact with a #N suffix for the incoming GymOWl bill instead
        # when the local invoice is an old import (different FY context).
        if invoice.endswith('/218') or '#G' in invoice:
            # Prefer suffix for notoriously reused low numbers
            n = 2
            while PaymentHistory.objects.filter(invoice_number=f'{invoice}#{n}').exists():
                n += 1
            return f'{invoice}#{n}'

        new_inv = allocate_invoice_number()
        old = existing.invoice_number
        existing.invoice_number = new_inv
        existing.generate_invoice = False
        existing.notes = (
            (existing.notes or '').rstrip()
            + f'\n[delta-import] Freed {old} for GymOWl {phone}; reassigned to {new_inv}'
        ).strip()
        existing.save(update_fields=['invoice_number', 'generate_invoice', 'notes'])
        self.stdout.write(f'Reassigned {old} ({existing.member.name}) → {new_inv}')
        return invoice

    def _import_pack(self, pack: dict) -> dict:
        member_raw = pack.get('member') or {}
        name = (member_raw.get('name') or pack.get('name') or '').strip()
        mobile = member_raw.get('mobile_number') or member_raw.get('mobile_no') or ''
        phone = normalize_member_phone(mobile)
        if not phone:
            raise CommandError(f'No phone for {name}')

        pays = pack.get('payments_since') or []
        if not pays:
            return {'skipped': True, 'reason': 'no_payments_since', 'name': name, 'phone': phone}

        member = Member.objects.filter(phone=phone).first()
        created_member = False
        if not member:
            first, last = _split_name(name)
            gender_raw = str(member_raw.get('gender') or '')
            gender = Member.GENDER_FEMALE if gender_raw in ('2', 'f', 'female', 'Female') else (
                Member.GENDER_MALE if gender_raw in ('1', 'm', 'male', 'Male') else ''
            )
            pin = terminal_pin(phone) or ''
            reg = allocate_reg_no('A')
            member = Member(
                reg_no=reg,
                name=name[:100],
                first_name=first,
                last_name=last,
                phone=phone,
                email=(member_raw.get('email') or '').strip() or None,
                gender=gender or None,
                dob=_date(member_raw.get('birth_date')),
                address=(member_raw.get('address') or '').strip(),
                emergency_contact_number=(member_raw.get('emergency_contact_number') or '')[:20],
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
            created_member = True

        active_rows = {a.get('user_payment_id'): a for a in (pack.get('active') or []) if a.get('user_payment_id')}
        imported_pays = []
        for pay_row in pays:
            invoice = (pay_row.get('invoice_no') or '').strip()
            if not invoice:
                continue
            # Already present for this member
            existing_same = PaymentHistory.objects.filter(
                invoice_number=invoice,
                member=member,
            ).first()
            if existing_same:
                imported_pays.append({'invoice': invoice, 'skipped': 'already_present', 'payment_id': existing_same.pk})
                continue

            invoice = self._free_invoice_if_needed(invoice, phone)
            if PaymentHistory.objects.filter(invoice_number=invoice).exists():
                # still taken after free attempt
                n = 2
                base = invoice
                while PaymentHistory.objects.filter(invoice_number=f'{base}#{n}').exists():
                    n += 1
                invoice = f'{base}#{n}'

            um = pay_row.get('um') or {}
            active = active_rows.get(pay_row.get('id')) or next(
                (a for a in (pack.get('active') or []) if a.get('id') == pay_row.get('membership_id')),
                None,
            )
            months = _months_from_um(um, active)
            pkg = _package_for_months(months)
            start = _date(um.get('start_date') or (active or {}).get('start_date'))
            end = _date(um.get('end_date') or (active or {}).get('end_date'))
            if not start or not end:
                raise CommandError(f'Missing membership dates for {name} {invoice}')

            paid = _money(pay_row.get('paid'))
            balance = _money(pay_row.get('balance'))
            discount = _money(pay_row.get('discount'))
            due = _date(pay_row.get('due_date'))
            inv_date = _date(pay_row.get('invoice_date'))
            cgst, sgst = _gst_halves(paid)

            # Expire overlapping active gym periods ending after new start
            MemberMembership.objects.filter(
                member=member,
                membership_type='Gym',
                status=MemberMembership.STATUS_ACTIVE,
                end_date__gte=start,
            ).exclude(start_date=start, end_date=end).update(status=MemberMembership.STATUS_EXPIRED)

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
                    f'GymOWl delta import membership {um.get("id") or pay_row.get("membership_id")}\n'
                    f'GymOWl user_id={pack.get("user_id")} payment_id={pay_row.get("id")}'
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
                rem_amount_due_date=due if balance > 0 else None,
                discount_amount=discount if discount else None,
                payment_type='GYM',
                payment_method='',
                apply_taxes=True,
                cgst_amount=cgst,
                sgst_amount=sgst,
                generate_invoice=False,
                invoice_number=invoice,
                notes=(
                    f'GymOWl delta import since 2026-11-28\n'
                    f'GymOWl payment_id={pay_row.get("id")} plan={um.get("plan_name") or pkg.name}'
                ),
            )
            pay.save()
            create_invoice_lines(
                pay,
                [line_spec_from_period(period=period, amount=paid, package=pkg)],
            )
            sync_payment_due_device_access(pay)
            imported_pays.append({
                'invoice': invoice,
                'payment_id': pay.pk,
                'period_id': period.pk,
                'amount': str(paid),
                'rem': str(balance),
            })

        return {
            'skipped': False,
            'created_member': created_member,
            'member_id': member.pk,
            'reg_no': member.reg_no,
            'name': member.name,
            'phone': member.phone,
            'payments': imported_pays,
        }
