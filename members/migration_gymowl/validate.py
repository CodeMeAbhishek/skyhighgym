"""Validate normalized rows and export vs JSON coverage diffs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .normalize import read_jsonl
from .parse_exports import inventory_exports


def _phone_ok(phone: str) -> bool:
    if not phone:
        return True
    return bool(re.fullmatch(r'\+\d{10,15}', phone))


def validate_run(run_dir: Path) -> dict[str, Any]:
    norm = run_dir / 'normalized'
    report: dict[str, Any] = {
        'ok': True,
        'errors': [],
        'warnings': [],
        'counts': {},
        'export_inventory': inventory_exports(run_dir / 'exports'),
    }

    members = read_jsonl(norm / 'members.jsonl')
    memberships = read_jsonl(norm / 'memberships.jsonl')
    payments = read_jsonl(norm / 'payments.jsonl')
    followups = read_jsonl(norm / 'followups.jsonl')

    report['counts'] = {
        'members': len(members),
        'memberships': len(memberships),
        'payments': len(payments),
        'followups': len(followups),
        'packages': len(read_jsonl(norm / 'packages.jsonl')),
        'expenses': len(read_jsonl(norm / 'expenses.jsonl')),
    }

    phones: set[str] = set()
    for m in members:
        phone = m.get('phone') or ''
        if phone and not _phone_ok(phone):
            report['errors'].append(f'bad_phone:{phone}')
        if phone:
            if phone in phones:
                report['warnings'].append(f'duplicate_phone_in_normalized:{phone}')
            phones.add(phone)
        if not (m.get('name') or '').strip():
            report['errors'].append('member_missing_name')

    member_phones = {m.get('phone') for m in members if m.get('phone')}
    member_clients = {m.get('gymowl_client_id') for m in members if m.get('gymowl_client_id')}

    orphan_mm = 0
    for mm in memberships:
        phone = mm.get('phone') or ''
        cid = mm.get('gymowl_client_id') or ''
        if phone and phone in member_phones:
            continue
        if cid and cid in member_clients:
            continue
        orphan_mm += 1
    if orphan_mm:
        report['warnings'].append(f'memberships_without_member_match:{orphan_mm}')

    orphan_pay = 0
    invoices: set[str] = set()
    dup_invoice_count = 0
    for p in payments:
        inv = (p.get('invoice_number') or '').strip()
        if inv:
            if inv in invoices:
                dup_invoice_count += 1
            invoices.add(inv)
        phone = p.get('phone') or ''
        cid = p.get('gymowl_client_id') or ''
        if phone and phone in member_phones:
            continue
        if cid and cid in member_clients:
            continue
        if p.get('gymowl_user_id'):
            continue
        orphan_pay += 1
    if orphan_pay:
        report['warnings'].append(f'payments_without_member_match:{orphan_pay}')
    # GymOWl multi-plan sales reuse one Bill No across lines — expected, not a hard fail.
    if dup_invoice_count:
        report['warnings'].append(
            f'duplicate_invoice_rows:{dup_invoice_count}_extra_lines_same_bill_no'
        )
    report['counts']['unique_invoices'] = len(invoices)

    orphan_fu = 0
    for fu in followups:
        phone = fu.get('phone') or ''
        if phone and phone not in member_phones:
            orphan_fu += 1
    if orphan_fu:
        report['warnings'].append(f'followups_phone_not_in_members:{orphan_fu}')

    # Export vs normalized count sanity
    inv = report['export_inventory']
    if inv.get('members', {}).get('rows') and report['counts']['members'] == 0:
        report['errors'].append('members_export_present_but_normalized_empty')

    if report['errors']:
        report['ok'] = False

    out = run_dir / 'logs' / 'validate.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    return report
