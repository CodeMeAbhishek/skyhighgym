"""
Pre-flight checks for the packaged desktop EXE.

Run with the same env the EXE uses:
  DEBUG=False VisionFitnessGYM_PACKAGING=1

Fails the build if templates / static / brand assets would 500 under DEBUG=False.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path


STATIC_LITERAL_RE = re.compile(r"""\{\%\s*static\s+['\"]([^'\"]+)['\"]\s*\%\}""")


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def collect_literal_static_paths(root: Path) -> set[str]:
    paths: set[str] = set()
    for pattern in ('templates/**/*.html', 'members/templates/**/*.html', 'crm/templates/**/*.html'):
        for html in root.glob(pattern):
            text = html.read_text(encoding='utf-8', errors='ignore')
            paths.update(STATIC_LITERAL_RE.findall(text))
    return paths


def main() -> int:
    root = _project_root()
    os.chdir(root)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
    os.environ['DEBUG'] = 'False'
    os.environ['VisionFitnessGYM_PACKAGING'] = '1'

    # Keep DB path local so Django can boot without EXE decrypt flow
    if not os.environ.get('APP_DB_PATH') and (root / 'db.sqlite3').exists():
        os.environ['APP_DB_PATH'] = str(root / 'db.sqlite3')

    errors: list[str] = []

    import django
    from django.conf import settings
    from django.contrib.staticfiles import finders
    from django.contrib.staticfiles.storage import staticfiles_storage
    from django.test import Client

    django.setup()

    if settings.DEBUG:
        errors.append('DEBUG is True during packaging validation (must be False)')

    storage_name = settings.STATICFILES_STORAGE
    if 'Manifest' in storage_name:
        errors.append(
            f'STATICFILES_STORAGE is Manifest-based ({storage_name}). '
            'Packaged EXE must use CompressedStaticFilesStorage.'
        )

    # Brand paths used via {% static gym.logo %} / {% static gym.signature %}
    brand_paths = {
        getattr(settings, 'GYM_LOGO_STATIC', 'img/VFG.jpg'),
        getattr(settings, 'GYM_SIGNATURE_STATIC', 'img/authorized_signature.png'),
    }

    required = collect_literal_static_paths(root) | brand_paths
    # Always require the known login/base assets
    required |= {'favicon.ico', 'notifications.css', 'notifications.js'}

    static_root = Path(settings.STATIC_ROOT)
    for rel in sorted(required):
        if not rel or rel.startswith('gym.'):
            # Variable form without quotes — covered via brand_paths
            continue
        on_disk = (static_root / rel.replace('/', os.sep)).is_file()
        found = finders.find(rel)
        try:
            url = staticfiles_storage.url(rel)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"staticfiles_storage.url({rel!r}) raised: {exc}")
            continue
        if not on_disk and not found:
            errors.append(f"Missing static file for template path: {rel}")
        if not url:
            errors.append(f'static URL empty for: {rel}')

    # Smoke-test the same pages that previously 500'd under DEBUG=False
    client = Client()
    smoke_urls = [
        '/',
        '/accounts/login/',
    ]
    for path in smoke_urls:
        try:
            resp = client.get(path, HTTP_HOST='127.0.0.1')
        except Exception as exc:  # noqa: BLE001
            errors.append(f'GET {path} raised: {exc}')
            continue
        if resp.status_code >= 500:
            body = ''
            try:
                body = resp.content.decode('utf-8', errors='replace')[:500]
            except Exception:
                pass
            errors.append(f'GET {path} returned {resp.status_code}. Body: {body}')

    # PDF stack required by invoice / plan export (client EXE failed without these)
    for mod in (
        'xhtml2pdf',
        'reportlab',
        'reportlab.graphics.barcode',
        'reportlab.graphics.barcode.code128',
        'PIL',
        'html5lib',
        'docx',
    ):
        try:
            __import__(mod)
        except Exception as exc:  # noqa: BLE001
            errors.append(f'PDF dependency import failed: {mod} ({exc})')

    # Smoke-test PDF render (same path invoice/plan use)
    try:
        from members.utils.invoice_pdf import html_to_pdf, sanitize_html_for_pdf

        sample = sanitize_html_for_pdf(
            '<html><body><h1>VFG PDF smoke test</h1><p>OK</p></body></html>'
        )
        pdf_bytes = html_to_pdf(sample)
        if not pdf_bytes or len(pdf_bytes) < 50:
            errors.append('html_to_pdf returned empty/too-small PDF')
    except Exception as exc:  # noqa: BLE001
        errors.append(f'html_to_pdf smoke test failed: {exc}')

    # CSRF origins required for HTTP EXE login
    trusted = set(getattr(settings, 'CSRF_TRUSTED_ORIGINS', []) or [])
    for origin in ('http://127.0.0.1:8000', 'http://localhost:8000'):
        if origin not in trusted:
            errors.append(f'CSRF_TRUSTED_ORIGINS missing {origin} (EXE login POST would fail)')

    for mod_name in ('email_validator', 'dns', 'dns.resolver'):
        try:
            __import__(mod_name)
        except ImportError:
            errors.append(
                f'Missing packaging dependency import {mod_name!r} '
                '(install email-validator + dnspython from requirements-exe.txt)'
            )

    if errors:
        print('PACKAGING VALIDATION FAILED:')
        for e in errors:
            print(f'  - {e}')
        return 1

    print(
        f'PACKAGING VALIDATION OK ({len(required)} static paths, smoke GET / + login, PDF deps)'
    )
    return 0


if __name__ == '__main__':
    sys.exit(main())
