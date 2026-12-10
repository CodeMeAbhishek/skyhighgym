"""Backfill GymOWl export fields that were normalized but not written on first import.

- Membership add_on_days (counter only — end_date already from Excel)
- Membership status (Active/Past → ACTIVE/EXPIRED)
- Member email / dob / gender from memberships export
- Employees from trainers + attendance names; assign membership trainers
- StaffShift from emp_attendance export
- Payment sale_type → payment_type; closed_by / handle_by / trainer into notes
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from members.migration_gymowl.normalize import read_jsonl
from members.models import (
    Employee,
    Member,
    MemberMembership,
    PaymentHistory,
    StaffShift,
)


def _parse_int(val) -> int:
    raw = str(val or '').strip()
    if not raw:
        return 0
    m = re.search(r'(\d+)', raw)
    return int(m.group(1)) if m else 0


def _parse_time(raw: str):
    text = (raw or '').strip()
    if not text:
        return None
    for fmt in (
        '%d-%m-%Y %I:%M %p',
        '%d-%m-%Y %H:%M:%S',
        '%d-%m-%Y %H:%M',
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%d %H:%M',
        '%I:%M %p',
        '%H:%M:%S',
        '%H:%M',
    ):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def _parse_date(raw: str):
    text = (raw or '').strip()[:10]
    if not text:
        return None
    for fmt in ('%Y-%m-%d', '%d-%m-%Y'):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _sale_type_to_payment_type(sale_type: str, membership_type: str = '') -> str:
    s = (sale_type or '').lower()
    if 'upgrade' in s:
        return 'UPGRADE'
    if 'resale' in s:
        return 'RESALE'
    if 'transfer' in s:
        return 'TRANSFER'
    mt = (membership_type or '').lower()
    if 'personal' in mt or mt in {'pp', 'pt'}:
        return 'PP'
    return 'GYM'


def _norm_name(name: str) -> str:
    return re.sub(r'\s+', ' ', (name or '').strip()).casefold()


class Command(BaseCommand):
    help = 'Backfill missing GymOWl export fields into SHG (add-ons, status, trainers, attendance, …).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--run',
            default='RUN_20261128_170249',
            help='artifacts/gymowl-extract/RUN_* folder name',
        )
        parser.add_argument('--dry-run', action='store_true')

    def handle(self, *args, **options):
        run = Path(options['run'])
        if not run.is_absolute():
            run = Path('artifacts/gymowl-extract') / run
        if not run.is_dir():
            raise CommandError(f'Run not found: {run}')

        dry = bool(options['dry_run'])
        idmap_path = run / 'maps' / 'gymowl_to_shg.json'
        if not idmap_path.is_file():
            raise CommandError(f'Missing id map: {idmap_path}')
        idmap = json.loads(idmap_path.read_text(encoding='utf-8'))
        mm_map = {str(k): int(v) for k, v in (idmap.get('memberships') or {}).items()}
        pay_by_inv = {str(k): int(v) for k, v in (idmap.get('payments_by_invoice') or {}).items()}
        members_by_phone = {str(k): int(v) for k, v in (idmap.get('members_by_phone') or {}).items()}

        memberships = read_jsonl(run / 'normalized' / 'memberships.jsonl')
        payments = read_jsonl(run / 'normalized' / 'payments.jsonl')
        attendance = read_jsonl(run / 'normalized' / 'attendance.jsonl')

        stats = {
            'addon': 0,
            'status': 0,
            'member_profile': 0,
            'employees': 0,
            'trainer_links': 0,
            'shifts': 0,
            'payments': 0,
            'skipped': 0,
        }

        def run_body():
            # --- Employees from trainers + attendance ---
            emp_by_name: dict[str, Employee] = {}
            for e in Employee.objects.all():
                emp_by_name[_norm_name(e.name)] = e

            def ensure_employee(name: str, phone: str = '', job_role: str = Employee.JOB_TRAINER) -> Employee | None:
                label = re.sub(r'\s+', ' ', (name or '').strip())
                if not label:
                    return None
                key = _norm_name(label)
                if key in emp_by_name:
                    return emp_by_name[key]
                if dry:
                    stats['employees'] += 1
                    emp_by_name[key] = None  # type: ignore
                    return None
                emp = Employee.objects.create(
                    name=label[:100],
                    phone=(phone or '')[:20],
                    job_role=job_role,
                    is_active=True,
                    notes='Imported from GymOWl',
                )
                emp_by_name[key] = emp
                stats['employees'] += 1
                return emp

            for row in memberships:
                ensure_employee(row.get('trainer') or '', job_role=Employee.JOB_TRAINER)
            for row in attendance:
                ensure_employee(
                    row.get('name') or '',
                    phone=row.get('phone') or '',
                    job_role=Employee.JOB_OTHER,
                )

            # --- Memberships: addon, status, trainer; Members: email/dob/gender ---
            for row in memberships:
                mid = str(row.get('gymowl_membership_id') or '').strip()
                mm_pk = mm_map.get(mid)
                if not mm_pk:
                    stats['skipped'] += 1
                    continue
                try:
                    mm = MemberMembership.all_objects.select_related('member').get(pk=mm_pk)
                except MemberMembership.DoesNotExist:
                    stats['skipped'] += 1
                    continue

                updates = []
                addon = _parse_int(row.get('addon_days'))
                if addon and int(mm.add_on_days or 0) != addon:
                    if not dry:
                        mm.add_on_days = addon
                    updates.append('add_on_days')
                    stats['addon'] += 1

                status_raw = (row.get('membership_status') or '').strip().lower()
                want_status = None
                if status_raw == 'past':
                    want_status = MemberMembership.STATUS_EXPIRED
                elif status_raw == 'active':
                    want_status = MemberMembership.STATUS_ACTIVE
                if want_status and mm.status != want_status:
                    if not dry:
                        mm.status = want_status
                    updates.append('status')
                    stats['status'] += 1

                trainer_name = (row.get('trainer') or '').strip()
                if trainer_name:
                    emp = emp_by_name.get(_norm_name(trainer_name))
                    if emp and mm.assigned_trainer_id != emp.pk:
                        if not dry:
                            mm.assigned_trainer = emp
                            mm.trainer = emp
                        updates.append('trainer')
                        stats['trainer_links'] += 1

                if updates and not dry:
                    fields = set()
                    if 'add_on_days' in updates:
                        fields.add('add_on_days')
                    if 'status' in updates:
                        fields.add('status')
                    if 'trainer' in updates:
                        fields.update({'assigned_trainer', 'trainer'})
                    note = (mm.notes or '').strip()
                    if addon and f'Add-on days (imported): {addon}' not in note:
                        note = (note + f'\nAdd-on days (imported): {addon}').strip()
                        mm.notes = note
                        fields.add('notes')
                    mm.save(update_fields=list(fields))

                # Enrich member profile from membership row
                member = mm.member
                m_updates = []
                email = (row.get('email') or '').strip()
                if email and not (member.email or '').strip():
                    if not dry:
                        member.email = email[:255]
                    m_updates.append('email')
                dob = _parse_date(str(row.get('dob') or ''))
                if dob and not member.dob:
                    if not dry:
                        member.dob = dob
                    m_updates.append('dob')
                gender = row.get('gender')
                if gender and not member.gender:
                    if not dry:
                        member.gender = gender
                    m_updates.append('gender')
                if m_updates:
                    stats['member_profile'] += 1
                    if not dry:
                        member.save(update_fields=m_updates)

            # --- Payments ---
            for row in payments:
                inv = (row.get('invoice_number') or '').strip()
                pay_pk = pay_by_inv.get(inv)
                if not pay_pk:
                    stats['skipped'] += 1
                    continue
                try:
                    pay = PaymentHistory.all_objects.get(pk=pay_pk)
                except PaymentHistory.DoesNotExist:
                    stats['skipped'] += 1
                    continue
                ptype = _sale_type_to_payment_type(
                    row.get('sale_type') or '',
                    row.get('membership_type') or '',
                )
                note_bits = []
                sale = (row.get('sale_type') or '').strip()
                if sale:
                    note_bits.append(f'Sale type: {sale}')
                closed = (row.get('closed_by') or '').strip()
                if closed:
                    note_bits.append(f'Closed by: {closed}')
                handle = (row.get('handle_by') or '').strip()
                if handle:
                    note_bits.append(f'Handle by: {handle}')
                trainer = (row.get('trainer') or '').strip()
                if trainer:
                    note_bits.append(f'Trainer: {trainer}')
                extra = ' | '.join(note_bits)
                changed = False
                if pay.payment_type != ptype and ptype in {c[0] for c in PaymentHistory.PAYMENT_TYPE_CHOICES}:
                    if not dry:
                        pay.payment_type = ptype
                    changed = True
                notes = (pay.notes or '').strip()
                if extra and extra not in notes:
                    if not dry:
                        pay.notes = (notes + ('\n' if notes else '') + extra).strip()
                    changed = True
                if changed:
                    stats['payments'] += 1
                    if not dry:
                        pay.save(update_fields=['payment_type', 'notes'])

            # --- Staff shifts from emp attendance ---
            for row in attendance:
                name = (row.get('name') or '').strip()
                emp = emp_by_name.get(_norm_name(name))
                if not emp and not dry:
                    stats['skipped'] += 1
                    continue
                work_date = _parse_date(str(row.get('date') or ''))
                start = _parse_time(row.get('in_time') or '')
                end = _parse_time(row.get('out_time') or '')
                if not work_date or not start:
                    stats['skipped'] += 1
                    continue
                if dry:
                    stats['shifts'] += 1
                    continue
                exists = StaffShift.objects.filter(
                    employee=emp,
                    work_date=work_date,
                    start_time=start,
                ).exists()
                if exists:
                    continue
                StaffShift.objects.create(
                    employee=emp,
                    work_date=work_date,
                    start_time=start,
                    end_time=end,
                    notes=(row.get('total_hours') or '')[:255],
                )
                stats['shifts'] += 1

            # Persist employee ids into idmap for future runs
            if not dry:
                emp_map = idmap.get('employees') or {}
                for key, emp in emp_by_name.items():
                    if emp is not None:
                        emp_map[key] = emp.pk
                idmap['employees'] = emp_map
                idmap_path.write_text(json.dumps(idmap, indent=2), encoding='utf-8')

        if dry:
            run_body()
        else:
            with transaction.atomic():
                run_body()

        self.stdout.write(self.style.SUCCESS(
            f"backfill dry_run={dry} addon={stats['addon']} status={stats['status']} "
            f"member_profile={stats['member_profile']} employees={stats['employees']} "
            f"trainer_links={stats['trainer_links']} shifts={stats['shifts']} "
            f"payments={stats['payments']} skipped={stats['skipped']}"
        ))
