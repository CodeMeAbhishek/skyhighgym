"""Tests for GymOWl pending-dues reconcile (match, #2 clear, due backfill, dry-run)."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from members.models import Member, MemberMembership, PaymentHistory
from members.utils.reconcile_dues import (
    PendingRow,
    apply_reconcile_plan,
    build_reconcile_plan,
    invoice_base,
    load_pending_rows,
)


class InvoiceBaseTests(TestCase):
    def test_strips_hash_suffix(self):
        self.assertEqual(invoice_base('SHGF/2026-27/179#2'), 'SHGF/2026-27/179')
        self.assertEqual(invoice_base('SHGF/2026-27/179'), 'SHGF/2026-27/179')
        self.assertEqual(invoice_base(''), '')


class ReconcilePlanTests(TestCase):
    def setUp(self):
        self.today = timezone.localdate()
        self.om = Member.objects.create(
            reg_no='R-OM',
            name='Om Vyas',
            phone='+919510844658',
            first_name='Om',
            last_name='Vyas',
        )
        self.ghost = Member.objects.create(
            reg_no='R-GH',
            name='Ghost Rem',
            phone='+919999990001',
            first_name='Ghost',
            last_name='Rem',
        )
        self.period_om = MemberMembership.objects.create(
            member=self.om,
            membership_type='Gym',
            program_type='GP',
            plan='Yearly',
            start_date=self.today - timedelta(days=100),
            end_date=self.today + timedelta(days=200),
            status=MemberMembership.STATUS_ACTIVE,
        )
        self.period_ghost = MemberMembership.objects.create(
            member=self.ghost,
            membership_type='Gym',
            program_type='GP',
            plan='Yearly',
            start_date=self.today - timedelta(days=100),
            end_date=self.today + timedelta(days=200),
            status=MemberMembership.STATUS_ACTIVE,
        )
        # SHG has #2 suffix; GymOWl pending is clean base invoice
        self.pay_om = PaymentHistory.objects.create(
            member=self.om,
            period=self.period_om,
            payment_date=date(2026, 8, 11),
            amount=Decimal('6000.00'),
            rem_amount=Decimal('6000.00'),
            rem_amount_due_date=None,
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/179#2',
            generate_invoice=False,
        )
        # Leftover rem not in GymOWl pending
        self.pay_ghost = PaymentHistory.objects.create(
            member=self.ghost,
            period=self.period_ghost,
            payment_date=date(2026, 7, 1),
            amount=Decimal('6500.00'),
            rem_amount=Decimal('6500.00'),
            rem_amount_due_date=None,
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/999#2',
            generate_invoice=False,
        )

    def test_match_hash_suffix_syncs_rem_and_due(self):
        rows = [
            PendingRow(
                invoice='SHGF/2026-27/179',
                balance=Decimal('6000'),
                due=date(2026, 9, 11),
                name='Om Vyas',
                mobile='9510844658',
            )
        ]
        plan = build_reconcile_plan(rows)
        self.assertEqual(len(plan.sync), 1)
        self.assertEqual(plan.sync[0].payment_id, self.pay_om.pk)
        self.assertEqual(plan.sync[0].new_rem, Decimal('6000'))
        self.assertEqual(plan.sync[0].new_due, date(2026, 9, 11))
        self.assertEqual(len(plan.clear), 1)
        self.assertEqual(plan.clear[0].payment_id, self.pay_ghost.pk)

    def test_clear_hash2_leftover(self):
        rows = [
            PendingRow(
                invoice='SHGF/2026-27/179',
                balance=Decimal('6000'),
                due=date(2026, 9, 11),
                name='Om Vyas',
                mobile='9510844658',
            )
        ]
        plan = build_reconcile_plan(rows)
        cleared_ids = {a.payment_id for a in plan.clear}
        self.assertIn(self.pay_ghost.pk, cleared_ids)
        self.assertNotIn(self.pay_om.pk, cleared_ids)

    @patch('members.utils.scheduled_blocks.sync_payment_due_device_access')
    def test_commit_backfills_due_and_clears_ghost(self, mock_sync):
        rows = [
            PendingRow(
                invoice='SHGF/2026-27/179',
                balance=Decimal('6000'),
                due=date(2026, 9, 11),
                name='Om Vyas',
                mobile='9510844658',
            )
        ]
        plan = build_reconcile_plan(rows)
        dry = apply_reconcile_plan(plan, commit=False)
        self.assertFalse(dry['commit'])
        self.pay_om.refresh_from_db()
        self.assertIsNone(self.pay_om.rem_amount_due_date)
        self.pay_ghost.refresh_from_db()
        self.assertEqual(self.pay_ghost.rem_amount, Decimal('6500.00'))

        summary = apply_reconcile_plan(plan, commit=True, sync_biometric=True)
        self.assertEqual(summary['synced'], 1)
        self.assertEqual(summary['cleared'], 1)
        self.pay_om.refresh_from_db()
        self.pay_ghost.refresh_from_db()
        self.assertEqual(self.pay_om.rem_amount, Decimal('6000'))
        self.assertEqual(self.pay_om.rem_amount_due_date, date(2026, 9, 11))
        self.assertEqual(self.pay_ghost.rem_amount, Decimal('0'))
        self.assertIsNone(self.pay_ghost.rem_amount_due_date)
        self.assertEqual(mock_sync.call_count, 2)

    def test_dry_run_command_does_not_write(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'pending.json'
            path.write_text(
                '''{
                  "rows": [
                    {
                      "invoice": "SHGF/2026-27/179",
                      "balance": 6000,
                      "due": "2026-09-11",
                      "name": "Om Vyas",
                      "mobile": "9510844658"
                    }
                  ]
                }''',
                encoding='utf-8',
            )
            call_command('reconcile_gymowl_pending_dues', file=str(path))
        self.pay_om.refresh_from_db()
        self.assertIsNone(self.pay_om.rem_amount_due_date)
        self.pay_ghost.refresh_from_db()
        self.assertEqual(self.pay_ghost.rem_amount, Decimal('6500.00'))

    def test_load_pending_json(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'p.json'
            path.write_text(
                '{"rows":[{"invoice":"A/1","balance":100,"due":"2026-01-02","name":"X","mobile":"9000000000"}]}',
                encoding='utf-8',
            )
            rows = load_pending_rows(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].invoice, 'A/1')
        self.assertEqual(rows[0].balance, Decimal('100'))
        self.assertEqual(rows[0].due, date(2026, 1, 2))

    def test_invoice_member_mismatch_goes_manual(self):
        """Same invoice number on a different SHG member must not sync rem."""
        other = Member.objects.create(
            reg_no='R-OTH',
            name='Other Person',
            phone='+919900001111',
            first_name='Other',
            last_name='Person',
        )
        period = MemberMembership.objects.create(
            member=other,
            membership_type='Gym',
            program_type='GP',
            plan='Yearly',
            start_date=self.today - timedelta(days=10),
            end_date=self.today + timedelta(days=100),
            status=MemberMembership.STATUS_ACTIVE,
        )
        PaymentHistory.objects.create(
            member=other,
            period=period,
            payment_date=self.today,
            amount=Decimal('6500'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/304',
            generate_invoice=False,
        )
        rows = [
            PendingRow(
                invoice='SHGF/2026-27/304',
                balance=Decimal('6500'),
                due=date(2026, 12, 30),
                name='Vidhya Shreegod',
                mobile='9510500821',
            )
        ]
        plan = build_reconcile_plan(rows)
        self.assertEqual(len(plan.sync), 0)
        self.assertEqual(len(plan.ambiguous), 1)
        self.assertEqual(plan.ambiguous[0].reason, 'invoice_member_mismatch')

    def test_hash_sibling_preferred_over_wrong_exact(self):
        """Clean GymOWl invoice matches #2 when exact bill sits on another member."""
        other = Member.objects.create(
            reg_no='R-WRONG',
            name='Wrong Holder',
            phone='+919900002222',
            first_name='Wrong',
            last_name='Holder',
        )
        period = MemberMembership.objects.create(
            member=other,
            membership_type='Gym',
            program_type='GP',
            plan='Yearly',
            start_date=self.today - timedelta(days=10),
            end_date=self.today + timedelta(days=100),
            status=MemberMembership.STATUS_ACTIVE,
        )
        PaymentHistory.objects.create(
            member=other,
            period=period,
            payment_date=self.today,
            amount=Decimal('100'),
            rem_amount=Decimal('0'),
            payment_type='GYM',
            payment_method='CASH',
            invoice_number='SHGF/2026-27/179',
            generate_invoice=False,
        )
        rows = [
            PendingRow(
                invoice='SHGF/2026-27/179',
                balance=Decimal('6000'),
                due=date(2026, 9, 11),
                name='Om Vyas',
                mobile='9510844658',
            )
        ]
        plan = build_reconcile_plan(rows)
        self.assertEqual(len(plan.sync), 1)
        self.assertEqual(plan.sync[0].payment_id, self.pay_om.pk)
        self.assertEqual(plan.sync[0].shg_invoice, 'SHGF/2026-27/179#2')
