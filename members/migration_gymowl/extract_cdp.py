"""Lane A CDP extract helpers — emit fetch script + save page payloads.

Actual authenticated fetches run via Comet/Cursor CDP:
  Runtime.evaluate(fetch(url, {credentials:'include'}))

This module writes allowlist metadata and provides save/paginate helpers used by
`manage.py extract_gymowl_cdp` and scripts/extract_gymowl_cdp.mjs.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .allowlist import ALLOWLIST_GET, to_json


BASE = 'https://admin.gymowl.in'


def ensure_run_meta(run_dir: Path) -> None:
    meta = run_dir / 'meta'
    meta.mkdir(parents=True, exist_ok=True)
    (meta / 'allowlist_get.json').write_text(
        json.dumps(to_json(), indent=2),
        encoding='utf-8',
    )


def build_url(uri: str, params: dict | None = None) -> str:
    uri = uri.lstrip('/')
    url = f'{BASE}/{uri}'
    if params:
        url = f'{url}?{urlencode(params)}'
    return url


def save_page(run_dir: Path, entity: str, page: int, payload: Any) -> Path:
    folder = run_dir / 'raw' / entity
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f'page_{page:05d}.json'
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    return path


def update_coverage(run_dir: Path, entity: str, pages: int, rows: int, status: str = 'ok') -> None:
    path = run_dir / 'logs' / 'coverage.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            data = {}
    data[entity] = {'pages': pages, 'rows': rows, 'status': status, 'ts': int(time.time())}
    path.write_text(json.dumps(data, indent=2), encoding='utf-8')


def extract_items(payload: Any) -> list:
    if payload is None:
        return []
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ('data', 'members', 'list', 'results', 'payments', 'enquiries', 'followups', 'users'):
            val = payload.get(key)
            if isinstance(val, list):
                return val
            if isinstance(val, dict) and isinstance(val.get('data'), list):
                return val['data']
    return []


BROWSER_FETCH_SNIPPET = '''
async function gymowlFetch(path, params) {
  const qs = params ? ('?' + new URLSearchParams(params).toString()) : '';
  const url = path.startsWith('http') ? path : ('https://admin.gymowl.in/' + path.replace(/^\\//,'' ) + qs);
  const res = await fetch(url, { credentials: 'include', headers: { 'Accept': 'application/json' } });
  const text = await res.text();
  let body = null;
  try { body = JSON.parse(text); } catch (e) { body = { _raw: text.slice(0, 2000) }; }
  return { ok: res.ok, status: res.status, url, body };
}
'''


def list_paginated_endpoints() -> list[dict]:
    return [e for e in ALLOWLIST_GET if e.get('paginate')]
