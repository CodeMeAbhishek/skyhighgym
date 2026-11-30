"""Prepare Lane A extract metadata; optional save of CDP JSON payloads from stdin/files."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from members.migration_gymowl.allowlist import ALLOWLIST_GET, UI_EXPORT_ROUTES, to_json
from members.migration_gymowl.extract_cdp import ensure_run_meta, extract_items, save_page, update_coverage
from members.migration_gymowl.parse_exports import inventory_exports


class Command(BaseCommand):
    help = (
        'Write allowlist + export checklist for a RUN. '
        'Use with Comet CDP fetch to save pages: --save-entity members --page N --file payload.json'
    )

    def add_arguments(self, parser):
        parser.add_argument('--run', required=True, help='RUN_* folder under artifacts/gymowl-extract')
        parser.add_argument('--init-only', action='store_true', help='Only write meta files')
        parser.add_argument('--save-entity', help='Entity folder under raw/')
        parser.add_argument('--page', type=int, default=1)
        parser.add_argument('--file', help='JSON payload file to store as a page')
        parser.add_argument('--print-allowlist', action='store_true')

    def handle(self, *args, **options):
        run = Path(options['run'])
        if not run.is_absolute():
            run = Path('artifacts/gymowl-extract') / run
        run.mkdir(parents=True, exist_ok=True)
        ensure_run_meta(run)

        exports = run / 'exports'
        exports.mkdir(parents=True, exist_ok=True)
        inv = inventory_exports(exports)

        checklist_lines = [
            '# GymOWl UI export checklist',
            '',
            'OTP-gated exports: human completes OTP in Comet. Do not automate OTP.',
            '',
            '| Route | Suggested name | On-disk status |',
            '|-------|----------------|----------------|',
        ]
        for row in UI_EXPORT_ROUTES:
            on_disk = row.get('on_disk')
            status = 'PRESENT' if on_disk and (exports / on_disk).is_file() else (
                'PRESENT' if any(
                    (exports / n).is_file() for n in [row['name'], on_disk or '']
                ) else 'MISSING'
            )
            # Prefer inventory status
            for kind, meta in inv.items():
                if on_disk and meta.get('path') == on_disk:
                    status = meta.get('status', status)
            checklist_lines.append(
                f"| `{row['uri']}` | `{row['name']}` | {status} |"
            )
        checklist_lines.append('')
        checklist_lines.append('## reports/ inventory (this run exports/)')
        for kind, meta in inv.items():
            checklist_lines.append(
                f"- **{kind}**: {meta.get('status')} path={meta.get('path')} rows={meta.get('rows')}"
            )

        (run / 'meta' / 'ui_export_checklist.md').write_text(
            '\n'.join(checklist_lines) + '\n', encoding='utf-8'
        )
        (run / 'meta' / 'reports_inventory.md').write_text(
            '# reports inventory\n\n```json\n'
            + json_dumps(inv)
            + '\n```\n',
            encoding='utf-8',
        )

        if options['print_allowlist']:
            self.stdout.write(json_dumps(to_json()))

        if options['init_only'] or not options['save_entity']:
            self.stdout.write(self.style.SUCCESS(f'Meta ready under {run / "meta"}'))
            self.stdout.write('Paginated endpoints:')
            for ep in ALLOWLIST_GET:
                if ep.get('paginate'):
                    self.stdout.write(f"  - {ep['uri']} → raw/{ep['entity']}/")
            return

        entity = options['save_entity']
        path = Path(options['file'] or '')
        if not path.is_file():
            raise CommandError('--file JSON payload required with --save-entity')
        payload = json.loads(path.read_text(encoding='utf-8'))
        out = save_page(run, entity, options['page'], payload)
        items = extract_items(payload)
        update_coverage(run, entity, pages=options['page'], rows=len(items))
        self.stdout.write(self.style.SUCCESS(f'Saved {out} items={len(items)}'))


def json_dumps(obj) -> str:
    import json
    return json.dumps(obj, indent=2, ensure_ascii=False, default=str)
