"""Parse Lane B GymOWl OTP XLS/CSV exports under reports/ or RUN/exports/."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import load_workbook


PREFERRED_EXPORTS: dict[str, list[str]] = {
    'members': ['members.xlsx', 'members_list.csv'],
    'memberships': ['memberships (1).xlsx', 'memberships.xlsx', 'memberships.csv'],
    'followups': ['followups.xlsx', 'follow_up_export.csv'],
    'sales': ['sale_report (1).xlsx', 'sale_report.xlsx', 'sales_report.csv'],
    'balance_due': ['balance_due_report (1).xlsx', 'balance_due_report.xlsx'],
    'due_membership': ['due_membership_report.xlsx'],
    'expired': ['expired_member_report (1).xlsx', 'expired_member_report.xlsx'],
    'pt': ['pt_report.xlsx'],
    'expenses': ['expense.xlsx', 'expenses.csv'],
    'emp_attendance': ['emp_attendance_report.xlsx'],
    'enquiry': ['enquiry.xlsx', 'enquiry_export.csv'],
    'enquiry_open': ['enquiry_open.xlsx'],
    'enquiry_closed': ['enquiry_closed.xlsx'],
    'coupons': ['coupons.csv', 'coupon_export.csv'],
}


def _blank(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float):
        try:
            import math
            if math.isnan(val):
                return True
        except Exception:
            pass
    s = str(val).strip()
    return s == '' or s.lower() in {'nan', 'none', 'n/a'}


def resolve_export_file(exports_dir: Path, kind: str) -> Path | None:
    for name in PREFERRED_EXPORTS.get(kind, []):
        p = exports_dir / name
        if p.is_file():
            return p
    return None


def read_tabular(path: Path) -> tuple[list[str], list[dict[str, Any]]]:
    suffix = path.suffix.lower()
    if suffix in {'.xlsx', '.xlsm', '.xls'}:
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        rows_iter = ws.iter_rows(values_only=True)
        header = next(rows_iter, None)
        if not header:
            wb.close()
            return [], []
        cols = [str(c).strip() if c is not None else f'col_{i}' for i, c in enumerate(header)]
        out: list[dict[str, Any]] = []
        for row in rows_iter:
            if row is None or all(_blank(c) for c in row):
                continue
            out.append({cols[i]: row[i] if i < len(row) else None for i in range(len(cols))})
        wb.close()
        return cols, out

    # CSV
    import csv
    with path.open('r', encoding='utf-8-sig', newline='') as fh:
        reader = csv.DictReader(fh)
        cols = list(reader.fieldnames or [])
        rows = [dict(r) for r in reader if any(not _blank(v) for v in r.values())]
        return cols, rows


def inventory_exports(exports_dir: Path) -> dict[str, dict[str, Any]]:
    inv: dict[str, dict[str, Any]] = {}
    for kind in PREFERRED_EXPORTS:
        path = resolve_export_file(exports_dir, kind)
        if not path:
            inv[kind] = {'path': None, 'rows': 0, 'status': 'MISSING'}
            continue
        cols, rows = read_tabular(path)
        inv[kind] = {
            'path': path.name,
            'rows': len(rows),
            'columns': cols[:40],
            'status': 'OK',
        }
    return inv


def load_all_exports(exports_dir: Path) -> dict[str, list[dict[str, Any]]]:
    data: dict[str, list[dict[str, Any]]] = {}
    for kind in PREFERRED_EXPORTS:
        path = resolve_export_file(exports_dir, kind)
        if not path:
            data[kind] = []
            continue
        _, rows = read_tabular(path)
        data[kind] = rows
    return data
