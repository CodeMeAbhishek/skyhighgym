"""
Bulk-push all active, non-blocked members to a specific device.

Usage:
    py -3 manage.py push_members_to_device --device-sn NCD8250200429 [--dry-run]
"""

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Queue ENROLL commands for all active members on a specific device.'

    def add_arguments(self, parser):
        parser.add_argument('--device-sn', required=True, help='Device serial number, e.g. NCD8250200429')
        parser.add_argument('--dry-run', action='store_true', help='Show count without queuing.')

    def handle(self, *args, **options):
        from members.models import Device, DeviceCommandLog, DeviceCommandQueue, GymProfileSettings, Member
        from members.utils.device_access import _enroll_cmd_body, _next_cmd_id, device_commands_live

        sn = options['device_sn']
        dry_run = options['dry_run']

        try:
            device = Device.objects.get(serial_number=sn)
        except Device.DoesNotExist:
            raise CommandError(f'Device {sn} not found. Run setup_devices first.')

        gym = GymProfileSettings.load()
        if not gym.allow_push_fingerprint:
            self.stdout.write('allow_push_fingerprint is disabled — aborting.')
            return

        live = device_commands_live()
        members_qs = (
            Member.all_objects.filter(is_device_blocked=False, phone__isnull=False)
            .exclude(phone='')
        )

        queued = 0
        skipped = 0
        for member in members_qs.iterator():
            pin = member.terminal_pin
            if not pin:
                skipped += 1
                continue
            if dry_run:
                self.stdout.write(f'  [dry-run] Would enroll: {member.name} PIN={pin}')
                queued += 1
                continue
            cmd_body = _enroll_cmd_body(pin, member.name)
            log = DeviceCommandLog.objects.create(
                member=member,
                action=DeviceCommandLog.ACTION_ENROLL,
                status=DeviceCommandLog.STATUS_QUEUED if live else DeviceCommandLog.STATUS_DRY_RUN,
                device_user_id=pin,
                detail=f'Bulk push to {device.name or sn}',
                requested_by=None,
            )
            if live:
                DeviceCommandQueue.objects.create(
                    device=device,
                    cmd_id=_next_cmd_id(device),
                    cmd_body=cmd_body,
                    linked_log=log,
                )
                queued += 1

        mode = '[DRY RUN] ' if dry_run else ''
        self.stdout.write(
            f'{mode}push_members_to_device done: device={sn} queued={queued} '
            f'skipped_no_pin={skipped} live={live}'
        )
