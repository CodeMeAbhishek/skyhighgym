"""
Ensure both eSSL X2008 terminals are registered in the Device table with
the correct role (Primary / Secondary) and a human-readable name.

Safe to run repeatedly — uses update_or_create; never deletes.

Usage:
    python manage.py setup_devices
    python manage.py setup_devices --dry-run
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.db import transaction

DEVICES = [
    {
        'serial_number': 'NCD8250200425',
        'name': 'Main Entrance (ESSL X2008)',
        'model': 'AI MARS',
        'device_type': 'P',  # Primary — first unit already punching
        'is_active': True,
    },
    {
        'serial_number': 'NCD8250200429',
        'name': 'Second Entrance (ESSL X2008)',
        'model': 'AI MARS',
        'device_type': 'S',  # Secondary
        'is_active': True,
    },
]


class Command(BaseCommand):
    help = 'Upsert both eSSL X2008 device rows with correct role and name'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be created/updated without touching the DB',
        )

    def handle(self, *args, **options):
        from members.models import Device

        dry_run = options['dry_run']

        for spec in DEVICES:
            sn = spec['serial_number']
            existing = Device.objects.filter(serial_number=sn).first()

            if dry_run:
                if existing:
                    self.stdout.write(
                        f'  [dry-run] WOULD UPDATE {sn}: '
                        f'name={spec["name"]!r} role={spec["device_type"]!r}'
                    )
                else:
                    self.stdout.write(
                        f'  [dry-run] WOULD CREATE {sn}: '
                        f'name={spec["name"]!r} role={spec["device_type"]!r}'
                    )
                continue

            with transaction.atomic():
                device, created = Device.objects.update_or_create(
                    serial_number=sn,
                    defaults={
                        'name': spec['name'],
                        'model': spec['model'],
                        'device_type': spec['device_type'],
                        'is_active': spec['is_active'],
                    },
                )

            action = 'Created' if created else 'Updated'
            self.stdout.write(
                self.style.SUCCESS(
                    f'  {action}: {sn} → role={device.device_type!r} '
                    f'name={device.name!r} active={device.is_active}'
                )
            )

        if not dry_run:
            self.stdout.write(self.style.SUCCESS('Done. Both devices registered.'))
