"""Reconcile SHG rem_amount against GymOWl pending-balance snapshot."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable

from members.utils.phone import digits_only


_HASH_SUFFIX = re.compile(r'#\d+$')


def invoice_base(invoice: str | None) -> str:
    """Strip trailing #N import-dup suffixes (e.g. SHGF/2026-27/179#2 → …/179)."""
    inv = (invoice or '').strip()
    if not inv:
        return ''
    return _HASH_SUFFIX.sub('', inv)


def _as_decimal(val: Any) -> Decimal:
    if val is None or val == '':
        return Decimal('0')
    if isinstance(val, Decimal):
        return val
    raw = str(val).replace(',', '').replace('₹', '').strip()
    try:
        return Decimal(raw)
    except (InvalidOperation, ValueError):
        return Decimal('0')


def _as_date(val: Any) -> date | None:
    if val is None or val == '':
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    raw = str(val).strip()
    for fmt in (
        '%Y-%m-%d', '%d-%m-%Y', '%d/%m/%Y', '%d %b %Y', '%d %b, %Y',
    ):
        try:
            return datetime.strptime(raw[:32], fmt).date()
        except ValueError:
            continue
    return None


def _phone10(val: Any) -> str:
    digits = digits_only(val)
    if len(digits) >= 10:
        return digits[-10:]
    return digits


def _norm_name(val: Any) -> str:
    return re.sub(r'\s+', ' ', str(val or '').strip().lower())


@dataclass
class PendingRow:
    invoice: str
    balance: Decimal
    due: date | None = None
    name: str = ''
    mobile: str = ''
    gymowl_id: int | None = None
    source: dict = field(default_factory=dict)

    @property
    def phone10(self) -> str:
        return _phone10(self.mobile)


def load_pending_rows(path: str | Path) -> list[PendingRow]:
    """Load GymOWl pending snapshot from JSON (or XLS with invoice/balance columns)."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f'Pending file not found: {p}')

    suffix = p.suffix.lower()
    if suffix == '.json':
        return _load_pending_json(p)
    if suffix in {'.xlsx', '.xls'}:
        return _load_pending_xlsx(p)
    raise ValueError(f'Unsupported pending file type: {suffix} (use .json or .xlsx)')


def _load_pending_json(path: Path) -> list[PendingRow]:
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    raw_rows = data.get('rows') if isinstance(data, dict) else data
    if not isinstance(raw_rows, list):
        raise ValueError('JSON pending file must be a list or {\"rows\": [...]}')
    out: list[PendingRow] = []
    for r in raw_rows:
        if not isinstance(r, dict):
            continue
        inv = str(r.get('invoice') or r.get('invoice_no') or r.get('invoice_number') or '').strip()
        if not inv:
            continue
        out.append(
            PendingRow(
                invoice=inv,
                balance=_as_decimal(r.get('balance') if r.get('balance') is not None else r.get('rem_amount')),
                due=_as_date(r.get('due') or r.get('payment_due_date') or r.get('due_date')),
                name=str(r.get('name') or r.get('member_name') or ''),
                mobile=str(r.get('mobile') or r.get('mobile_no') or r.get('phone') or ''),
                gymowl_id=r.get('id') if isinstance(r.get('id'), int) else None,
                source=r,
            )
        )
    return out


def _load_pending_xlsx(path: Path) -> list[PendingRow]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header = [str(c or '').strip().lower() for c in next(rows_iter)]
    except StopIteration:
        return []

    def col(*names: str) -> int | None:
        for n in names:
            if n in header:
                return header.index(n)
        return None

    i_inv = col('invoice', 'invoice_no', 'invoice number', 'invoice_number', 'bill no', 'bill_no')
    i_bal = col('balance', 'remaining', 'rem_amount', 'due amount', 'pending')
    i_due = col('due', 'due_date', 'payment_due_date', 'due date')
    i_name = col('name', 'member', 'member_name', 'member name')
    i_mob = col('mobile', 'mobile_no', 'phone', 'mobile number')
    if i_inv is None or i_bal is None:
        raise ValueError('XLS must include invoice and balance columns')

    out: list[PendingRow] = []
    for row in rows_iter:
        if not row:
            continue
        inv = str(row[i_inv] or '').strip()
        if not inv:
            continue
        out.append(
            PendingRow(
                invoice=inv,
                balance=_as_decimal(row[i_bal]),
                due=_as_date(row[i_due]) if i_due is not None else None,
                name=str(row[i_name] or '') if i_name is not None else '',
                mobile=str(row[i_mob] or '') if i_mob is not None else '',
            )
        )
    return out


@dataclass
class MatchAction:
    kind: str  # sync | clear | unmatched | ambiguous
    gymowl_invoice: str = ''
    payment_id: int | None = None
    shg_invoice: str = ''
    member_id: int | None = None
    member_name: str = ''
    old_rem: Decimal = Decimal('0')
    new_rem: Decimal = Decimal('0')
    old_due: date | None = None
    new_due: date | None = None
    reason: str = ''

    def to_dict(self) -> dict:
        d = asdict(self)
        d['old_rem'] = str(self.old_rem)
        d['new_rem'] = str(self.new_rem)
        d['old_due'] = self.old_due.isoformat() if self.old_due else None
        d['new_due'] = self.new_due.isoformat() if self.new_due else None
        return d


@dataclass
class ReconcilePlan:
    sync: list[MatchAction] = field(default_factory=list)
    clear: list[MatchAction] = field(default_factory=list)
    unmatched: list[MatchAction] = field(default_factory=list)
    ambiguous: list[MatchAction] = field(default_factory=list)
    before_rem_total: Decimal = Decimal('0')
    before_rem_count: int = 0
    after_rem_total: Decimal = Decimal('0')
    after_rem_count: int = 0

    def to_dict(self) -> dict:
        return {
            'before_rem_count': self.before_rem_count,
            'before_rem_total': str(self.before_rem_total),
            'after_rem_count': self.after_rem_count,
            'after_rem_total': str(self.after_rem_total),
            'sync_count': len(self.sync),
            'clear_count': len(self.clear),
            'unmatched_count': len(self.unmatched),
            'ambiguous_count': len(self.ambiguous),
            'sync': [a.to_dict() for a in self.sync],
            'clear': [a.to_dict() for a in self.clear],
            'unmatched': [a.to_dict() for a in self.unmatched],
            'ambiguous': [a.to_dict() for a in self.ambiguous],
        }


def _member_phone10(member) -> str:
    return _phone10(getattr(member, 'phone', '') or '')


def _member_matches_row(member, row: PendingRow) -> bool:
    mp = _member_phone10(member)
    if row.phone10 and mp and row.phone10 == mp:
        return True
    if row.name and _norm_name(member.name) == _norm_name(row.name):
        return True
    # first+last fallback
    full = f'{getattr(member, "first_name", "")} {getattr(member, "last_name", "")}'
    if row.name and _norm_name(full) == _norm_name(row.name):
        return True
    return False


def _pick_candidate(candidates: list, row: PendingRow):
    """Return (payment, reason) or (None, ambiguity_reason).

    When GymOWl supplies phone or name, the SHG member must match — invoice
    collision alone is not enough (import reused bill numbers across people).
    """
    if not candidates:
        return None, 'no_shg_invoice'

    identity_required = bool(row.phone10 or row.name)
    if identity_required:
        identity_hits = [p for p in candidates if _member_matches_row(p.member, row)]
        if len(identity_hits) == 1:
            why = 'phone' if row.phone10 and _member_phone10(identity_hits[0].member) == row.phone10 else 'name'
            return identity_hits[0], f'{why}_match'
        if len(identity_hits) > 1:
            # Prefer rem>0 among identity hits
            rem_hits = [p for p in identity_hits if (p.rem_amount or 0) > 0]
            if len(rem_hits) == 1:
                return rem_hits[0], 'identity_sole_rem'
            return None, f'ambiguous_identity:{len(identity_hits)}'
        # Invoice exists in SHG but on a different member — manual review
        return None, 'invoice_member_mismatch'

    if len(candidates) == 1:
        return candidates[0], 'sole_invoice_no_identity'

    rem_hits = [p for p in candidates if (p.rem_amount or 0) > 0]
    if len(rem_hits) == 1:
        return rem_hits[0], 'sole_rem_candidate'

    return None, f'ambiguous:{len(candidates)}_candidates'


def build_reconcile_plan(pending_rows: Iterable[PendingRow]) -> ReconcilePlan:
    """Plan rem sync + leftover clear without writing."""
    from members.models import PaymentHistory

    rows = list(pending_rows)
    plan = ReconcilePlan()

    rem_qs = (
        PaymentHistory.all_objects.filter(rem_amount__gt=0)
        .select_related('member')
        .order_by('pk')
    )
    rem_payments = list(rem_qs)
    plan.before_rem_count = len(rem_payments)
    plan.before_rem_total = sum((p.rem_amount or Decimal('0')) for p in rem_payments)

    # Index all payments with invoice numbers for matching (not only rem>0 —
    # GymOWl pending may already be partially wrong on SHG rem).
    all_invoiced = list(
        PaymentHistory.all_objects.exclude(invoice_number='')
        .select_related('member')
        .order_by('pk')
    )
    by_exact: dict[str, list] = {}
    by_base: dict[str, list] = {}
    for p in all_invoiced:
        inv = (p.invoice_number or '').strip()
        by_exact.setdefault(inv, []).append(p)
        base = invoice_base(inv)
        if base:
            by_base.setdefault(base, []).append(p)

    matched_payment_ids: set[int] = set()
    matched_bases: set[str] = set()

    for row in rows:
        base = invoice_base(row.invoice)
        # Exact bill + #N siblings share a base; identity pick chooses the person.
        seen_ids: set[int] = set()
        candidates: list = []
        for pool in (by_exact.get(row.invoice) or [], by_base.get(base) or []):
            for p in pool:
                if p.pk in seen_ids:
                    continue
                seen_ids.add(p.pk)
                candidates.append(p)
        pay, reason = _pick_candidate(candidates, row)
        if pay is None:
            manual = reason.startswith('ambiguous') or reason in {
                'invoice_member_mismatch',
            }
            bucket = plan.ambiguous if manual else plan.unmatched
            bucket.append(
                MatchAction(
                    kind='ambiguous' if manual else 'unmatched',
                    gymowl_invoice=row.invoice,
                    reason=reason,
                    new_rem=row.balance,
                    new_due=row.due,
                    member_name=row.name,
                )
            )
            continue

        matched_payment_ids.add(pay.pk)
        matched_bases.add(invoice_base(pay.invoice_number) or row.invoice)
        old_rem = pay.rem_amount or Decimal('0')
        old_due = pay.rem_amount_due_date
        plan.sync.append(
            MatchAction(
                kind='sync',
                gymowl_invoice=row.invoice,
                payment_id=pay.pk,
                shg_invoice=(pay.invoice_number or '').strip(),
                member_id=pay.member_id,
                member_name=pay.member.name if pay.member_id else row.name,
                old_rem=old_rem,
                new_rem=row.balance,
                old_due=old_due,
                new_due=row.due,
                reason=reason,
            )
        )

    # Clear leftover rem not tied to a matched GymOWl pending bill.
    # Also clear rem on #suffix siblings of a matched base that weren't chosen.
    for p in rem_payments:
        if p.pk in matched_payment_ids:
            continue
        base = invoice_base(p.invoice_number)
        # If this leftover shares a base with a matched pending bill but wasn't
        # the chosen payment, clear it (classic #2 ghost rem).
        plan.clear.append(
            MatchAction(
                kind='clear',
                gymowl_invoice='',
                payment_id=p.pk,
                shg_invoice=(p.invoice_number or '').strip(),
                member_id=p.member_id,
                member_name=p.member.name if p.member_id else '',
                old_rem=p.rem_amount or Decimal('0'),
                new_rem=Decimal('0'),
                old_due=p.rem_amount_due_date,
                new_due=None,
                reason='not_in_gymowl_pending' + (f';base={base}' if base in matched_bases else ''),
            )
        )

    # Project after totals from plan (without DB write)
    after_by_id: dict[int, Decimal] = {
        p.pk: (p.rem_amount or Decimal('0')) for p in rem_payments
    }
    for a in plan.sync:
        if a.payment_id is None:
            continue
        after_by_id[a.payment_id] = a.new_rem
    for a in plan.clear:
        if a.payment_id is None:
            continue
        after_by_id[a.payment_id] = Decimal('0')
    # Newly synced payments that had rem=0 before
    for a in plan.sync:
        if a.payment_id and a.payment_id not in after_by_id:
            after_by_id[a.payment_id] = a.new_rem

    positive = [v for v in after_by_id.values() if v > 0]
    # Also include sync targets that create rem on previously-zero payments
    plan.after_rem_total = sum(positive, Decimal('0'))
    plan.after_rem_count = len(positive)
    return plan


def apply_reconcile_plan(
    plan: ReconcilePlan,
    *,
    commit: bool = False,
    sync_biometric: bool = True,
    requested_by=None,
) -> dict[str, Any]:
    """Apply sync + clear actions. Default dry-run (commit=False) writes nothing."""
    from django.db import transaction

    from members.models import PaymentHistory
    from members.utils.scheduled_blocks import sync_payment_due_device_access

    summary = {
        'commit': commit,
        'synced': 0,
        'cleared': 0,
        'skipped_unchanged': 0,
        'biometric_calls': 0,
    }
    if not commit:
        return summary

    actions = list(plan.sync) + list(plan.clear)
    with transaction.atomic():
        for action in actions:
            if action.payment_id is None:
                continue
            pay = (
                PaymentHistory.all_objects.select_related('member')
                .filter(pk=action.payment_id)
                .first()
            )
            if not pay:
                continue
            old_rem = pay.rem_amount or Decimal('0')
            old_due = pay.rem_amount_due_date
            new_rem = action.new_rem
            new_due = action.new_due if action.kind == 'sync' else None
            if old_rem == new_rem and old_due == new_due:
                summary['skipped_unchanged'] += 1
                continue
            pay.rem_amount = new_rem
            pay.rem_amount_due_date = new_due
            note_bit = (
                f'[gymowl-dues-reconcile {action.kind}] '
                f'{action.gymowl_invoice or action.shg_invoice}: '
                f'rem {old_rem}→{new_rem}'
            )
            pay.notes = ((pay.notes or '').rstrip() + '\n' + note_bit).strip()
            pay.save(update_fields=['rem_amount', 'rem_amount_due_date', 'notes'])
            if action.kind == 'sync':
                summary['synced'] += 1
            else:
                summary['cleared'] += 1
            if sync_biometric:
                sync_payment_due_device_access(pay, requested_by=requested_by)
                summary['biometric_calls'] += 1

    return summary
