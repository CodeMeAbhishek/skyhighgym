"""Reconcile SHG rem_amount to GymOWl Total Pending Payment snapshot."""

from __future__ import annotations

import json
from pathlib import Path

from decimal import Decimal

from django.core.management.base import BaseCommand, CommandError

from members.utils.reconcile_dues import (
    apply_reconcile_plan,
    build_reconcile_plan,
    load_pending_rows,
)


class Command(BaseCommand):
    help = (
        'Sync SHG PaymentHistory rem_amount/due dates to a GymOWl pending-balance '
        'JSON/XLS snapshot; clear leftover import rem. Dry-run by default; pass --commit to write.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--file',
            required=True,
            help='Path to gymowl_pending_balance_*.json (or .xlsx)',
        )
        parser.add_argument(
            '--commit',
            action='store_true',
            help='Persist rem/due updates (default is dry-run only)',
        )
        parser.add_argument(
            '--no-biometric',
            action='store_true',
            help='Skip sync_payment_due_device_access on commit',
        )
        parser.add_argument(
            '--report',
            default='',
            help='Optional path to write JSON report',
        )

    def handle(self, *args, **options):
        path = Path(options['file'])
        if not path.is_absolute():
            path = Path.cwd() / path
        try:
            rows = load_pending_rows(path)
        except (FileNotFoundError, ValueError) as exc:
            raise CommandError(str(exc)) from exc

        if not rows:
            raise CommandError(f'No pending rows in {path}')

        gymowl_total = sum((r.balance for r in rows), Decimal('0'))
        self.stdout.write(
            f'Loaded {len(rows)} GymOWl pending rows from {path} '
            f'(sum={gymowl_total})'
        )

        plan = build_reconcile_plan(rows)
        report = plan.to_dict()
        report['source_file'] = str(path)
        report['gymowl_row_count'] = len(rows)
        report['gymowl_total'] = str(gymowl_total)

        self.stdout.write(
            f'Before SHG rem: count={plan.before_rem_count} total={plan.before_rem_total}'
        )
        self.stdout.write(
            f'Plan: sync={len(plan.sync)} clear={len(plan.clear)} '
            f'unmatched={len(plan.unmatched)} ambiguous={len(plan.ambiguous)}'
        )
        self.stdout.write(
            f'Projected after rem: count={plan.after_rem_count} total={plan.after_rem_total}'
        )

        if plan.unmatched:
            self.stdout.write(self.style.WARNING('Unmatched GymOWl invoices:'))
            for a in plan.unmatched[:20]:
                self.stdout.write(
                    f'  - {a.gymowl_invoice} {a.member_name} rem={a.new_rem} ({a.reason})'
                )
        if plan.ambiguous:
            self.stdout.write(self.style.WARNING('Ambiguous matches (not auto-applied):'))
            for a in plan.ambiguous:
                self.stdout.write(f'  - {a.gymowl_invoice} {a.member_name} ({a.reason})')

        # Show a few sync / clear samples
        for a in plan.sync[:8]:
            self.stdout.write(
                f'  SYNC {a.shg_invoice or a.gymowl_invoice} '
                f'rem {a.old_rem}→{a.new_rem} due {a.old_due}→{a.new_due}'
            )
        if len(plan.sync) > 8:
            self.stdout.write(f'  … {len(plan.sync) - 8} more sync rows')
        for a in plan.clear[:5]:
            self.stdout.write(
                f'  CLEAR {a.shg_invoice} rem {a.old_rem}→0 ({a.reason})'
            )
        if len(plan.clear) > 5:
            self.stdout.write(f'  … {len(plan.clear) - 5} more clear rows')

        summary = apply_reconcile_plan(
            plan,
            commit=bool(options['commit']),
            sync_biometric=not options['no_biometric'],
        )
        report['apply'] = summary

        if options['commit']:
            try:
                from django.contrib.auth import get_user_model

                from members.audit_utils import log_activity

                actor = get_user_model().objects.filter(is_superuser=True).order_by('pk').first()
                if actor:
                    log_activity(
                        actor,
                        'reconcile_gymowl_pending_dues',
                        (
                            f'Committed dues reconcile from {path.name}: '
                            f'synced={summary["synced"]} cleared={summary["cleared"]} '
                            f'before={plan.before_rem_total} after≈{plan.after_rem_total}'
                        ),
                        additional_data={
                            'synced': summary['synced'],
                            'cleared': summary['cleared'],
                            'source': str(path),
                        },
                    )
            except Exception:
                pass
            self.stdout.write(self.style.SUCCESS(
                f'COMMITTED: synced={summary["synced"]} cleared={summary["cleared"]} '
                f'unchanged={summary["skipped_unchanged"]} bio={summary["biometric_calls"]}'
            ))
        else:
            self.stdout.write(self.style.WARNING(
                'Dry-run only — re-run with --commit to apply.'
            ))

        report_path = options['report']
        if report_path:
            out = Path(report_path)
            if not out.is_absolute():
                out = Path.cwd() / out
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(report, indent=2, default=str), encoding='utf-8')
            self.stdout.write(f'Report written → {out}')
        else:
            # Always emit compact JSON footer for piping
            self.stdout.write(json.dumps({
                'before_rem_count': plan.before_rem_count,
                'before_rem_total': str(plan.before_rem_total),
                'after_rem_count': plan.after_rem_count,
                'after_rem_total': str(plan.after_rem_total),
                'sync_count': len(plan.sync),
                'clear_count': len(plan.clear),
                'unmatched_count': len(plan.unmatched),
                'ambiguous_count': len(plan.ambiguous),
                'commit': bool(options['commit']),
                'apply': summary,
            }, indent=2))
