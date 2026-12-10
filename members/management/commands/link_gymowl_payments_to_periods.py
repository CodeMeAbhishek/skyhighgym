"""Attach imported GymOWl payments to the membership period they paid for.

GymOWl's sales export has a ``Package Start Date`` per bill. The first import
created payments with no ``period`` link, so Membership Analytics showed
"0 sold / ₹0 invoice" for memberships whose money was sitting unlinked.

Matching rules, strongest first:
  1. Member + ``package_start`` from the GymOWl extract → exactly one period.
  2. Same, but several periods share that start date → one-to-one assignment,
     preferring a period with no payment yet and where the amount matches the
     package price.

Payments already linked are never touched. ``--dry-run`` prints the plan.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import transaction

from members.models import MemberMembership, PaymentHistory, PaymentInvoiceLine

EXTRACT = Path('artifacts/gymowl-extract/RUN_20261128_170249/normalized/payments.jsonl')


def _load_extract(path: Path) -> dict[str, list[dict]]:
    by_invoice: dict[str, list[dict]] = defaultdict(list)
    if not path.is_file():
        return by_invoice
    with path.open(encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            invoice = (row.get('invoice_number') or '').strip()
            if invoice:
                by_invoice[invoice].append(row)
    return by_invoice


def _extract_starts(rows: list[dict]) -> set[date]:
    starts: set[date] = set()
    for row in rows:
        raw = (row.get('package_start') or '').strip()
        if not raw:
            continue
        try:
            starts.add(date.fromisoformat(raw[:10]))
        except ValueError:
            continue
    return starts


def _candidates(payment: PaymentHistory, by_invoice) -> list[MemberMembership]:
    starts = _extract_starts(by_invoice.get(payment.invoice_number or '', []))
    if not starts:
        return []
    found = MemberMembership.all_objects.filter(
        member_id=payment.member_id,
        start_date__in=starts,
    ).select_related('package')
    return list(found)


def _score(payment: PaymentHistory, period: MemberMembership, taken: bool) -> int:
    """Bigger is better."""
    score = 0
    if taken:
        score -= 100
    price = getattr(period.package, 'base_rate', None)
    billed = (payment.amount or Decimal('0')) + (payment.rem_amount or Decimal('0'))
    if price and price > 0:
        if abs((payment.amount or Decimal('0')) - price) < Decimal('0.01'):
            score += 10
        elif abs(billed - price) < Decimal('0.01'):
            score += 6
    if not PaymentHistory.all_objects.filter(period_id=period.pk).exists():
        score += 5
    if (period.program_type == 'PP') == (payment.payment_type == 'PP'):
        score += 2
    return score


class Command(BaseCommand):
    help = 'Link imported GymOWl payments to the membership period they paid for.'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true')
        parser.add_argument(
            '--fix-existing',
            action='store_true',
            help=(
                'Also move payments the first import attached to the wrong period, '
                'when the GymOWl extract points at a different start date.'
            ),
        )
        parser.add_argument(
            '--extract',
            default=str(EXTRACT),
            help='normalized/payments.jsonl from the GymOWl extract.',
        )

    def handle(self, *args, **options):
        dry = options['dry_run']
        by_invoice = _load_extract(Path(options['extract']))
        self.stdout.write(f'extract rows for {len(by_invoice)} invoices')

        if options['fix_existing']:
            self._fix_existing(by_invoice, dry)

        unattached = list(
            PaymentHistory.all_objects.filter(period__isnull=True).select_related('member')
        )
        self.stdout.write(f'unattached payments: {len(unattached)}')

        unique_links: list[tuple[PaymentHistory, MemberMembership]] = []
        ambiguous: dict[int, list[tuple[PaymentHistory, list[MemberMembership]]]] = defaultdict(list)
        no_match: list[PaymentHistory] = []

        for payment in unattached:
            cands = _candidates(payment, by_invoice)
            if not cands:
                no_match.append(payment)
            elif len(cands) == 1:
                unique_links.append((payment, cands[0]))
            else:
                ambiguous[payment.member_id].append((payment, cands))

        chosen: dict[int, int] = {}  # payment.pk -> period.pk

        for payment, period in unique_links:
            chosen[payment.pk] = period.pk

        # One-to-one assignment inside each ambiguous member group.
        for member_id, items in ambiguous.items():
            taken: set[int] = set()
            pairs = []
            for payment, cands in items:
                for period in cands:
                    pairs.append((_score(payment, period, False), payment, period))
            pairs.sort(key=lambda row: (-row[0], row[1].pk, row[2].pk))
            used_payments: set[int] = set()
            for score, payment, period in pairs:
                if payment.pk in used_payments or period.pk in taken:
                    continue
                used_payments.add(payment.pk)
                taken.add(period.pk)
                chosen[payment.pk] = period.pk

        self.stdout.write(
            f'planned links: unique={len(unique_links)} '
            f'ambiguous={len([1 for items in ambiguous.values() for _ in items])} '
            f'unresolved={len(no_match)} total_chosen={len(chosen)}'
        )
        for payment in no_match:
            self.stdout.write(
                f'  unresolved {payment.invoice_number} {payment.member.name} ₹{payment.amount}'
            )

        if dry:
            for pk, period_pk in list(chosen.items())[:20]:
                pay = PaymentHistory.all_objects.get(pk=pk)
                period = MemberMembership.all_objects.get(pk=period_pk)
                self.stdout.write(
                    f'  {pay.invoice_number} {pay.member.name} ₹{pay.amount} → {period.start_date} '
                    f'{period.package.name if period.package else "—"}'
                )
            return

        linked = 0
        lines_linked = 0
        with transaction.atomic():
            for payment_pk, period_pk in chosen.items():
                PaymentHistory.all_objects.filter(pk=payment_pk).update(period_id=period_pk)
                period = MemberMembership.all_objects.select_related('package').get(pk=period_pk)
                # Keep invoice lines pointing at the same period so the printed
                # invoice shows the plan dates instead of a blank line.
                for line in PaymentInvoiceLine.objects.filter(
                    payment_id=payment_pk, period__isnull=True
                ):
                    line.period_id = period_pk
                    if not line.package_id and period.package_id:
                        line.package_id = period.package_id
                    if not line.start_date:
                        line.start_date = period.start_date
                    if not line.end_date:
                        line.end_date = period.end_date
                    if not line.program_type:
                        line.program_type = period.program_type
                    line.save(
                        update_fields=[
                            'period', 'package', 'start_date', 'end_date', 'program_type',
                        ]
                    )
                    lines_linked += 1
                linked += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'linked {linked} payments, updated {lines_linked} invoice lines'
            )
        )
        self.stdout.write(
            f'remaining unattached: {PaymentHistory.all_objects.filter(period__isnull=True).count()}'
        )

    def _fix_existing(self, by_invoice, dry: bool) -> None:
        """Re-point payments the first import put on a period the extract disagrees with."""
        moved = 0
        skipped: list[tuple[PaymentHistory, object]] = []
        for payment in (
            PaymentHistory.all_objects.filter(period__isnull=False)
            .exclude(invoice_number='')
            .select_related('member', 'period')
            .order_by('pk')
        ):
            starts = _extract_starts(by_invoice.get(payment.invoice_number or '', []))
            if not starts or payment.period.start_date in starts:
                continue
            target_list = list(
                MemberMembership.all_objects.filter(
                    member_id=payment.member_id, start_date__in=starts
                )
            )
            if not target_list:
                skipped.append((payment, starts))
                continue
            # Several periods can share one start (GymOWl sold the same dates twice).
            # Prefer one the import is not yet recording this sale against.
            target = min(
                target_list,
                key=lambda mm: (
                    PaymentHistory.all_objects.filter(period_id=mm.pk)
                    .exclude(pk=payment.pk)
                    .count(),
                    mm.pk,
                ),
            )
            if not dry:
                PaymentHistory.all_objects.filter(pk=payment.pk).update(period=target)
                PaymentInvoiceLine.objects.filter(
                    payment_id=payment.pk, period_id=payment.period_id
                ).update(period=target)
            moved += 1
            payment.period_id = target.pk

        self.stdout.write(
            self.style.SUCCESS(f'existing links corrected: {moved}') if not dry
            else f'would correct existing links: {moved}'
        )
        for payment, starts in skipped:
            self.stdout.write(
                f'  left as-is {payment.invoice_number} {payment.member.name} '
                f'(extract start {sorted(starts)} not a single period)'
            )
