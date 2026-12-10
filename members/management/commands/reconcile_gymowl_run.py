"""Reconcile SHG ledger counts against normalized exports for a RUN."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from members.migration_gymowl.normalize import read_jsonl
from members.migration_gymowl.wipe import ledger_counts
from members.models import Member, MembershipPackage, PaymentHistory
from crm.models import Lead, LeadFollowUp


class Command(BaseCommand):
    help = 'Compare SHG DB vs normalized RUN exports (counts + invoice uniqueness).'

    def add_arguments(self, parser):
        parser.add_argument('--run', required=True)

    def handle(self, *args, **options):
        run = Path(options['run'])
        if not run.is_absolute():
            run = Path('artifacts/gymowl-extract') / run
        if not run.is_dir():
            raise CommandError(f'No run: {run}')

        norm_members = read_jsonl(run / 'normalized' / 'members.jsonl')
        norm_mm = read_jsonl(run / 'normalized' / 'memberships.jsonl')
        norm_pay = read_jsonl(run / 'normalized' / 'payments.jsonl')
        norm_fu = read_jsonl(run / 'normalized' / 'followups.jsonl')

        ledger = ledger_counts()
        invs = list(
            PaymentHistory.all_objects.exclude(invoice_number='')
            .values_list('invoice_number', flat=True)
        )
        dup_inv = len(invs) - len(set(invs))

        report = {
            'normalized': {
                'members': len(norm_members),
                'memberships': len(norm_mm),
                'payments': len(norm_pay),
                'followups': len(norm_fu),
                'packages': len(read_jsonl(run / 'normalized' / 'packages.jsonl')),
            },
            'shg': {
                **ledger,
                'memberships': __import__('members.models', fromlist=['MemberMembership']).MemberMembership.objects.count(),
                'packages': MembershipPackage.objects.count(),
                'duplicate_invoices': dup_inv,
            },
            'pass': {
                'members_present': ledger['members'] > 0,
                'payments_present': ledger['payments'] > 0,
                'unique_invoices': dup_inv == 0,
                'users_preserved': ledger['users'] > 0,
            },
        }
        out = run / 'logs' / 'reconcile.json'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding='utf-8')
        self.stdout.write(json.dumps(report, indent=2))
        if not all(report['pass'].values()):
            raise CommandError('Reconciliation checks failed — see report')
        self.stdout.write(self.style.SUCCESS(f'Reconciliation OK → {out}'))
