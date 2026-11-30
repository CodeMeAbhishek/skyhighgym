"""Normalize GymOWl JSON + XLS rows into SHG-shaped dicts (no DB writes)."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .parse_exports import load_all_exports


def _blank(val: Any) -> bool:
    if val is None:
        return True
    s = str(val).strip()
    return s == '' or s.lower() in {'nan', 'none', 'n/a', '-', '--'}


def _s(val: Any) -> str:
    if _blank(val):
        return ''
    return str(val).strip()


def _phone_e164(val: Any) -> str:
    raw = re.sub(r'\D', '', _s(val))
    if not raw:
        return ''
    if raw.startswith('91') and len(raw) == 12:
        return f'+{raw}'
    if len(raw) == 10:
        return f'+91{raw}'
    if raw.startswith('0') and len(raw) == 11:
        return f'+91{raw[1:]}'
    if _s(val).startswith('+'):
        return '+' + re.sub(r'\D', '', _s(val))
    return f'+{raw}' if raw else ''


def _client_id_digits(val: Any = None, *, phone: str = '') -> str:
    """GymOWl Client Id ≡ 10-digit mobile (Door PIN). Prefer explicit Client Id, else phone."""
    raw = re.sub(r'\D', '', _s(val))
    if len(raw) >= 10:
        return raw[-10:]
    if raw:
        return raw
    phone_digits = re.sub(r'\D', '', phone or '')
    if len(phone_digits) >= 10:
        return phone_digits[-10:]
    return phone_digits


def _as_date(val: Any) -> str | None:
    if _blank(val):
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    raw = _s(val)
    for fmt in (
        '%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%Y-%m-%d %H:%M:%S',
        '%d-%m-%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%Y-%m-%dT%H:%M:%S',
        '%d %b %Y', '%d %b, %Y', '%d-%b-%Y',
    ):
        try:
            return datetime.strptime(raw[:32].strip(), fmt).date().isoformat()
        except ValueError:
            continue
    # Excel serial
    try:
        from openpyxl.utils.datetime import from_excel
        if isinstance(val, (int, float)):
            return from_excel(val).date().isoformat()
    except Exception:
        pass
    return None


def _as_decimal(val: Any) -> str | None:
    if _blank(val):
        return None
    try:
        return str(Decimal(str(val).replace(',', '').strip()))
    except (InvalidOperation, ValueError):
        return None


def _gender(val: Any) -> str | None:
    s = _s(val).lower()
    if s.startswith('m'):
        return 'male'
    if s.startswith('f'):
        return 'female'
    if s in {'o', 'other'}:
        return 'other'
    return None


def _payment_method(val: Any) -> str:
    s = _s(val).upper()
    if 'UPI' in s:
        return 'UPI'
    if 'CARD' in s or 'CREDIT' in s or 'DEBIT' in s:
        return 'CARD'
    if 'CASH' in s:
        return 'CASH'
    if 'BANK' in s or 'NEFT' in s or 'IMPS' in s or 'RTGS' in s:
        return 'BANK_TRANSFER'
    if 'CHEQUE' in s or 'CHECK' in s:
        return 'CHEQUE'
    if 'WALLET' in s:
        return 'WALLET'
    if 'ONLINE' in s:
        return 'ONLINE'
    return 'OTHER' if s else ''


def _plan_category(plan_type: str, plan_name: str) -> str:
    blob = f'{plan_type} {plan_name}'.lower()
    if 'pt' in blob or 'personal' in blob:
        return 'PT'
    if 'group' in blob:
        return 'GROUP_EX'
    if 'transform' in blob:
        return 'TRANSFORMATION'
    if 'complete' in blob:
        return 'COMPLETE_FITNESS'
    return 'GENERAL_TRAINING'


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')


def read_jsonl(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    with path.open('r', encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def load_raw_json_pages(raw_dir: Path) -> list[dict]:
    """Flatten raw CDP page JSON files (arrays or {data:[...]} shapes)."""
    rows: list[dict] = []
    if not raw_dir.is_dir():
        return rows
    for path in sorted(raw_dir.glob('*.json')):
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            continue
        if isinstance(payload, list):
            rows.extend([r for r in payload if isinstance(r, dict)])
        elif isinstance(payload, dict):
            # Numeric-key dict == JSON array
            keys = list(payload.keys())
            if keys and all(str(k).isdigit() for k in keys):
                rows.extend(
                    payload[k] for k in sorted(keys, key=lambda x: int(x))
                    if isinstance(payload[k], dict)
                )
                continue
            for key in (
                'member_list', 'data', 'members', 'list', 'results',
                'payments', 'enquiries', 'followups', 'users',
            ):
                val = payload.get(key)
                if isinstance(val, list):
                    rows.extend([r for r in val if isinstance(r, dict)])
                    break
            else:
                if any(k in payload for k in ('id', 'mobile_number', 'mobileNumber', 'name')):
                    rows.append(payload)
    return rows


def normalize_from_exports(exports_dir: Path) -> dict[str, list[dict]]:
    raw = load_all_exports(exports_dir)
    members: list[dict] = []
    for r in raw.get('members') or []:
        phone = _phone_e164(r.get('Mobile Number') or r.get('mobile_number'))
        client_id = _client_id_digits(
            r.get('Client Id') or r.get('client_id') or r.get('Client ID'),
            phone=phone,
        )
        name = _s(r.get('Name') or r.get('name'))
        if not name and not phone:
            continue
        members.append({
            'source': 'export:members',
            'gymowl_client_id': client_id,
            'name': name,
            'phone': phone,
            'gender': _gender(r.get('Gender')),
            'status': _s(r.get('Status')),
            'cse': _s(r.get('Customer Service Executive')),
        })

    packages: dict[str, dict] = {}
    memberships: list[dict] = []
    for r in raw.get('memberships') or []:
        plan_name = _s(r.get('Plan Name'))
        plan_type = _s(r.get('Plan Type'))
        if plan_name and plan_name not in packages:
            packages[plan_name] = {
                'source': 'export:memberships',
                'name': plan_name,
                'plan_type': plan_type,
                'category': _plan_category(plan_type, plan_name),
                'duration': _s(r.get('Duration')),
                'session': _s(r.get('Session')),
            }
        mid = _s(r.get('Membership ID'))
        mm_phone = _phone_e164(r.get('Mobile Number'))
        memberships.append({
            'source': 'export:memberships',
            'gymowl_membership_id': mid,
            'gymowl_client_id': _client_id_digits(
                r.get('client ID') or r.get('Client Id') or r.get('Client ID'),
                phone=mm_phone,
            ),
            'name': _s(r.get('Name')),
            'phone': mm_phone,
            'email': _s(r.get('Email')),
            'gender': _gender(r.get('Gender')),
            'dob': _as_date(r.get('dob')),
            'plan_name': plan_name,
            'plan_type': plan_type,
            'start_date': _as_date(r.get('Start Date')),
            'end_date': _as_date(r.get('End Date')),
            'paid_amount': _as_decimal(r.get('Paid Amount')),
            'discount': _as_decimal(r.get('Discount')),
            'payment_date': _as_date(r.get('Payment Date')),
            'payment_mode': _payment_method(r.get('Mode of Payment')),
            'payment_status': _s(r.get('Payment Status')),
            'trainer': _s(r.get('Assigned Trainer')),
            'addon_days': _s(r.get('Add on Days')),
            'membership_status': _s(r.get('Membership Status')),
        })

    # Enrich members from memberships when missing
    by_phone = {m['phone']: m for m in members if m.get('phone')}
    by_client = {m['gymowl_client_id']: m for m in members if m.get('gymowl_client_id')}
    for mm in memberships:
        phone = mm.get('phone') or ''
        cid = mm.get('gymowl_client_id') or ''
        if phone and phone not in by_phone and cid not in by_client:
            row = {
                'source': 'export:memberships',
                'gymowl_client_id': cid,
                'name': mm.get('name') or '',
                'phone': phone,
                'gender': mm.get('gender'),
                'email': mm.get('email') or '',
                'dob': mm.get('dob'),
            }
            members.append(row)
            if phone:
                by_phone[phone] = row
            if cid:
                by_client[cid] = row

    payments: list[dict] = []
    for r in raw.get('sales') or []:
        inv = _s(r.get('Invoice Number') or r.get('Invoice No'))
        pay_phone = _phone_e164(r.get('Mobile Number'))
        payments.append({
            'source': 'export:sales',
            'gymowl_client_id': _client_id_digits(
                r.get('Client Id') or r.get('Client ID'),
                phone=pay_phone,
            ),
            'name': _s(r.get('Name')),
            'phone': pay_phone,
            'plan_name': _s(r.get('Plan Name')),
            'membership_type': _s(r.get('Membership Type')),
            'package_start': _as_date(r.get('Package Start Date')),
            'invoice_number': inv,
            'paid_amount': _as_decimal(r.get('Paid Amount') or r.get('Payment Amount')),
            'invoice_amount': _as_decimal(r.get('Invoice Amount/Grand Total')),
            'sgst': _as_decimal(r.get('SGST')),
            'cgst': _as_decimal(r.get('CGST')),
            'discount': _as_decimal(r.get('Discount')),
            'balance': _as_decimal(r.get('Balance Amount')),
            'payment_mode': _payment_method(r.get('Payment Mode')),
            'invoice_date': _as_date(r.get('Close Date/Invoice Date')),
            'payment_date': _as_date(r.get('Payment Date')),
            'trainer': _s(r.get('Assign Trainer')),
            'sale_type': _s(r.get('Sale Types')),
            'closed_by': _s(r.get('Closed By')),
            'handle_by': _s(r.get('Handle By')),
        })

    followups: list[dict] = []
    for r in raw.get('followups') or []:
        followups.append({
            'source': 'export:followups',
            'scheduled_at': _s(r.get('Follow Up Date & Time')),
            'followed_on': _s(r.get('Follow Up on Date & Time')),
            'follow_up_type': _s(r.get('Follow Up Type')),
            'name': _s(r.get('Name')),
            'phone': _phone_e164(r.get('Number')),
            'allocate': _s(r.get('Allocate')),
            'scheduled_by': _s(r.get('Scheduled By')),
            'convertibility': _s(r.get('Convertibility Status')),
            'comment': _s(r.get('Comment')),
        })

    def _norm_enquiry_row(r: dict, *, pipeline: str) -> dict | None:
        eid = r.get('ID') or r.get('Id') or r.get('id') or r.get('Enquiry No') or r.get('Enquiry No.')
        try:
            gymowl_id = int(str(eid).strip()) if eid is not None and str(eid).strip() else None
        except (TypeError, ValueError):
            gymowl_id = None
        name = _s(r.get('Name') or r.get('name'))
        phone = _phone_e164(r.get('Mobile Number') or r.get('Number') or r.get('mobile_no'))
        if not gymowl_id and not name and not phone:
            return None
        lead_type = _s(r.get('Lead Type') or r.get('lead_type'))
        return {
            'source': f'export:enquiry_{pipeline}',
            'gymowl_enquiry_id': gymowl_id,
            'enquiry_date': _as_date(r.get('Date of Enquiry') or r.get('created_at')),
            'name': name,
            'phone': phone,
            'gender': _gender(r.get('Gender')),
            'handle_by': _s(r.get('Handel By') or r.get('Handled By') or r.get('Handle By')),
            'lead_type': lead_type,
            'remark': _s(r.get('Remark/Summary') or r.get('Remark') or r.get('remarks_summary')),
            'created_by': _s(r.get('Created by') or r.get('Created By')),
            'pipeline': pipeline,  # open | closed
        }

    enquiries: list[dict] = []
    seen_enq: set[int] = set()
    for r in raw.get('enquiry_open') or []:
        row = _norm_enquiry_row(r, pipeline='open')
        if not row:
            continue
        eid = row.get('gymowl_enquiry_id')
        if eid and eid in seen_enq:
            continue
        if eid:
            seen_enq.add(eid)
        enquiries.append(row)
    for r in raw.get('enquiry_closed') or []:
        row = _norm_enquiry_row(r, pipeline='closed')
        if not row:
            continue
        eid = row.get('gymowl_enquiry_id')
        if eid and eid in seen_enq:
            continue
        if eid:
            seen_enq.add(eid)
        enquiries.append(row)
    # Fallback: combined export without open/closed split → treat as closed if not already seen
    if not enquiries:
        for r in raw.get('enquiry') or []:
            row = _norm_enquiry_row(r, pipeline='open')
            if row:
                enquiries.append(row)
    elif raw.get('enquiry'):
        # Fill any IDs present only in combined file
        for r in raw.get('enquiry') or []:
            row = _norm_enquiry_row(r, pipeline='closed')
            if not row:
                continue
            eid = row.get('gymowl_enquiry_id')
            if eid and eid in seen_enq:
                continue
            if eid:
                seen_enq.add(eid)
            # Prefer open tagging if ID is in open file set — already handled; leftovers = closed
            enquiries.append(row)

    expenses: list[dict] = []
    for r in raw.get('expenses') or []:
        expenses.append({
            'source': 'export:expenses',
            'expense_type': _s(r.get('Expense Type')),
            'description': _s(r.get('Description')),
            'expense_date': _as_date(r.get('Expense Date')),
            'staff_name': _s(r.get('Staff Name')),
            'amount': _as_decimal(r.get('Amount')),
            'payment_mode': _payment_method(r.get('Payment Mode')),
            'phone': _phone_e164(r.get('Mobile Number')),
        })

    attendance: list[dict] = []
    for r in raw.get('emp_attendance') or []:
        attendance.append({
            'source': 'export:emp_attendance',
            'name': _s(r.get('Name')),
            'phone': _phone_e164(r.get('Mobile Number')),
            'is_employee': _s(r.get('Employee')),
            'in_time': _s(r.get('In Time')),
            'out_time': _s(r.get('Out Time')),
            'total_hours': _s(r.get('Total Hours')),
            'date': _as_date(r.get('Date')),
            'shift': _s(r.get('Shift Time')),
        })

    return {
        'members': members,
        'packages': list(packages.values()),
        'memberships': memberships,
        'payments': payments,
        'followups': followups,
        'enquiries': enquiries,
        'expenses': expenses,
        'attendance': attendance,
        'balance_due': raw.get('balance_due') or [],
        'due_membership': raw.get('due_membership') or [],
        'expired': raw.get('expired') or [],
        'pt': raw.get('pt') or [],
    }


def merge_json_into_normalized(normalized: dict[str, list[dict]], run_dir: Path) -> dict[str, list[dict]]:
    """Overlay Lane A raw JSON where present (IDs preferred)."""
    raw_members = load_raw_json_pages(run_dir / 'raw' / 'members')
    if raw_members:
        enriched = []
        for r in raw_members:
            if r.get('deleted_at'):
                continue
            phone = _phone_e164(r.get('mobile_number') or r.get('mobileNumber') or r.get('phone'))
            gid = _s(r.get('id'))
            name = _s(r.get('name') or f"{r.get('firstName') or ''} {r.get('lastName') or ''}")
            enriched.append({
                'source': 'json:members',
                'gymowl_user_id': gid,
                'gymowl_client_id': _client_id_digits(
                    r.get('client_id') or r.get('clientId'),
                    phone=phone,
                ),
                'name': name.strip(),
                'phone': phone,
                'email': _s(r.get('email')),
                'gender': _gender(r.get('gender')),
                'dob': _as_date(r.get('birth_date') or r.get('birthDate')),
                'address': _s(r.get('address')),
                'city': _s(r.get('city')),
            })
        # Prefer JSON rows; keep export-only phones not in JSON
        by_phone = {m['phone']: m for m in enriched if m.get('phone')}
        for m in normalized.get('members') or []:
            if m.get('phone') and m['phone'] not in by_phone:
                enriched.append(m)
        normalized['members'] = enriched

    raw_pay = load_raw_json_pages(run_dir / 'raw' / 'payments')
    if raw_pay:
        pays = []
        for r in raw_pay:
            pays.append({
                'source': 'json:payments',
                'gymowl_payment_id': _s(r.get('id')),
                'gymowl_user_id': _s(r.get('user_id') or r.get('member_id')),
                'invoice_number': _s(r.get('invoice_number') or r.get('bill_no') or r.get('invoice_no')),
                'paid_amount': _as_decimal(r.get('amount') or r.get('paid_amount')),
                'payment_date': _as_date(r.get('payment_date') or r.get('created_at')),
                'payment_mode': _payment_method(r.get('payment_mode') or r.get('mode')),
                'phone': _phone_e164(r.get('mobile_number') or r.get('phone')),
                'name': _s(r.get('name') or r.get('member_name')),
            })
        # Keep export sales that have invoice numbers not in JSON
        invs = {p['invoice_number'] for p in pays if p.get('invoice_number')}
        for p in normalized.get('payments') or []:
            if p.get('invoice_number') and p['invoice_number'] not in invs:
                pays.append(p)
        normalized['payments'] = pays

    return normalized


def normalize_run(run_dir: Path) -> dict[str, int]:
    exports_dir = run_dir / 'exports'
    normalized = normalize_from_exports(exports_dir)
    normalized = merge_json_into_normalized(normalized, run_dir)
    out = run_dir / 'normalized'
    counts = {}
    for key, rows in normalized.items():
        if key in {'balance_due', 'due_membership', 'expired', 'pt'}:
            # keep raw reconcile sheets as-is jsonl of dicts
            write_jsonl(out / f'{key}.jsonl', rows if isinstance(rows, list) else [])
            counts[key] = len(rows) if isinstance(rows, list) else 0
            continue
        write_jsonl(out / f'{key}.jsonl', rows)
        counts[key] = len(rows)
    (out / 'coverage.json').write_text(json.dumps(counts, indent=2), encoding='utf-8')
    return counts
