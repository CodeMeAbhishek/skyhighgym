"""CSV / XLSX export helpers for Phase 4 reports."""

from __future__ import annotations

import csv
import io
from typing import Iterable, Sequence

from django.http import HttpResponse
from openpyxl import Workbook

from members.excel_utils import _populate_sheet
from members.utils.http_download import mark_file_download


def export_tabular(
    *,
    request,
    filename_base: str,
    headers: Sequence[str],
    rows: Iterable[Sequence],
    fmt: str = 'xlsx',
    date_cols: Sequence[int] | None = None,
    sheet_title: str = 'Report',
) -> HttpResponse:
    fmt = (fmt or 'xlsx').strip().lower()
    if fmt == 'csv':
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(list(headers))
        for row in rows:
            writer.writerow([_csv_cell(v) for v in row])
        response = HttpResponse(buffer.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{filename_base}.csv"'
        return mark_file_download(response, request)

    wb = Workbook()
    ws = wb.active
    ws.title = (sheet_title or 'Report')[:31]
    _populate_sheet(ws, list(headers), list(rows), date_cols=date_cols)
    response = HttpResponse(
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    )
    response['Content-Disposition'] = f'attachment; filename="{filename_base}.xlsx"'
    wb.save(response)
    return mark_file_download(response, request)


def _csv_cell(value):
    if value is None:
        return ''
    return value
