"""Pull device USERINFO (PIN→Name) from Fly and update Member.name."""

from __future__ import annotations

import requests
from django.conf import settings
from django.core.management.base import BaseCommand

from members.models import Member


class Command(BaseCommand):
    help = 'Sync member names from eSSL USERINFO queued on Fly.'

    def handle(self, *args, **options):
        base = (getattr(settings, 'PUNCH_FLY_BASE_URL', '') or '').rstrip('/')
        token = (getattr(settings, 'PUNCH_WEBHOOK_TOKEN', '') or '').strip()
        if not base or not token:
            self.stderr.write('Set PUNCH_FLY_BASE_URL and PUNCH_WEBHOOK_TOKEN')
            return

        headers = {'X-Punch-Token': token, 'Accept': 'application/json'}
        resp = requests.get(f'{base}/gym/users', headers=headers, params={'limit': 5000}, timeout=60)
        if resp.status_code != 200:
            self.stderr.write(f'Fly /gym/users failed: {resp.status_code} {resp.text[:200]}')
            return

        users = (resp.json() or {}).get('users') or []
        updated = created = skipped = 0
        for item in users:
            pin = str(item.get('pin') or '').strip()
            name = str(item.get('name') or '').strip()
            if not pin or not pin.isdigit() or len(pin) != 10:
                skipped += 1
                continue
            if not name:
                skipped += 1
                continue

            member = Member.objects.filter(phone=pin).first()
            if member:
                if member.name != name:
                    member.name = name[:100]
                    member.save(update_fields=['name'])
                    updated += 1
                    self.stdout.write(f'updated {pin} -> {name}')
            else:
                # Optional: only update existing seeded members (do not mass-create here)
                skipped += 1

        self.stdout.write(
            self.style.SUCCESS(
                f'Done. fly_users={len(users)} updated={updated} created={created} skipped={skipped}'
            )
        )
