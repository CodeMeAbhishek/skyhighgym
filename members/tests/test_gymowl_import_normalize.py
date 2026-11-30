"""Synthetic GymOWl export normalize/validate (no live PII)."""

from __future__ import annotations

from pathlib import Path

from django.test import SimpleTestCase

from members.migration_gymowl.normalize import normalize_from_exports, write_jsonl
from members.migration_gymowl.validate import validate_run


class GymowlNormalizeTests(SimpleTestCase):
    def test_normalize_members_and_sales(self):
        import openpyxl

        root = Path('artifacts/gymowl-extract/_test_fixture')
        exports = root / 'exports'
        exports.mkdir(parents=True, exist_ok=True)

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Worksheet'
        ws.append(['Name', 'Mobile Number', 'Client Id', 'Gender', 'Status', 'Customer Service Executive'])
        ws.append(['Test User', '9876543210', 'C1', 'Male', 'Active', 'Admin'])
        wb.save(exports / 'members.xlsx')
        wb.close()

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append([
            'Membership ID', 'client ID', 'Name', 'Mobile Number', 'Gender', 'dob', 'Email',
            'Plan Name', 'Plan Type', 'Duration', 'Session', 'Start Date', 'End Date',
            'Paid Amount', 'Discount', 'Payment Date', 'Mode of Payment', 'Payment Status',
            'Assigned Trainer', 'Add on Days', 'Membership Status',
        ])
        ws.append([
            'M1', 'C1', 'Test User', '9876543210', 'Male', '1990-01-01', 'a@b.com',
            'Monthly Gym', 'GT', '1 Month', '', '2026-01-01', '2026-02-01',
            '1000', '0', '2026-01-01', 'Cash', 'Paid', '', '0', 'Active',
        ])
        wb.save(exports / 'memberships (1).xlsx')
        wb.close()

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append([
            'Client Id', 'Name', 'Mobile Number', 'Membership Type', 'Plan Name', 'Package Start Date',
            'Duration', 'Invoice Number', 'Paid Amount', 'SGST', 'CGST', 'Payment Mode',
            'Payment Amount', 'Invoice Amount/Grand Total', 'Discount', 'Balance Amount',
            'Closed By', 'Handle By', 'Close Date/Invoice Date', 'Payment Date', 'Assign Trainer',
            'Sale Types', 'Firm Name', 'Firm Employee Name', 'Firm Address',
        ])
        ws.append([
            'C1', 'Test User', '9876543210', 'Gym', 'Monthly Gym', '2026-01-01',
            '1 Month', 'INV/26-27/1', '1000', '90', '90', 'Cash',
            '1000', '1180', '0', '0',
            'Admin', 'Admin', '2026-01-01', '2026-01-01', '',
            'Fresh', '', '', '',
        ])
        wb.save(exports / 'sale_report (1).xlsx')
        wb.close()

        data = normalize_from_exports(exports)
        self.assertGreaterEqual(len(data['members']), 1)
        self.assertEqual(data['members'][0]['phone'], '+919876543210')
        self.assertEqual(len(data['packages']), 1)
        self.assertEqual(data['payments'][0]['invoice_number'], 'INV/26-27/1')

        for key, rows in data.items():
            if isinstance(rows, list):
                write_jsonl(root / 'normalized' / f'{key}.jsonl', rows)
        report = validate_run(root)
        self.assertTrue(report['ok'], report)
