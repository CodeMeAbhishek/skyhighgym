"""
Hourly reader reconciliation: remove blocked members still on a door, and
copy active members (name + saved face) onto any door that is missing them.
"""

from __future__ import annotations

from django.utils import timezone

# Keep queues short: getrequest serves ~1 command/s when busy.
RECONCILE_BLOCK_BATCH = 250
RECONCILE_MISSING_BATCH = 50


def reconcile_blocked_on_readers(*, dry_run: bool = False, limit: int = RECONCILE_BLOCK_BATCH) -> dict:
    """
    Members flagged is_device_blocked who still appear on a DevicePinUser roster
    must be deleted from every active reader. Saved faces are kept (BLOCK contract).
    """
    from members.models import Device, DeviceCommandLog, DevicePinUser, GymProfileSettings, Member
    from members.utils.device_access import _delete_cmd_body, device_commands_live, queue_raw_command

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint:
        return {'skipped_config': True, 'queued_members': 0, 'queued_commands': 0, 'dry_run': dry_run}

    pins = list(
        DevicePinUser.objects.filter(matched_member__is_device_blocked=True)
        .values_list('pin', 'matched_member_id')
        .distinct()[:limit]
    )
    if not pins:
        return {'skipped_config': False, 'queued_members': 0, 'queued_commands': 0, 'dry_run': dry_run}

    devices = list(Device.objects.filter(is_active=True))
    live = device_commands_live() and not dry_run
    queued_commands = 0
    member_ids = set()

    for pin, member_id in pins:
        member_ids.add(member_id)
        if not live:
            queued_commands += len(devices)
            continue
        member = Member.all_objects.filter(pk=member_id).first()
        log = DeviceCommandLog.objects.create(
            member=member,
            action=DeviceCommandLog.ACTION_BLOCK,
            status=DeviceCommandLog.STATUS_QUEUED,
            device_user_id=pin,
            detail='auto: reconcile blocked member still on reader',
        )
        for device in devices:
            queue_raw_command(device, _delete_cmd_body(pin), log)
            queued_commands += 1
        DevicePinUser.objects.filter(pin=pin).delete()

    return {
        'skipped_config': False,
        'queued_members': len(member_ids),
        'queued_commands': queued_commands,
        'dry_run': dry_run or not device_commands_live(),
    }


def reconcile_missing_on_readers(*, dry_run: bool = False, limit: int = RECONCILE_MISSING_BATCH) -> dict:
    """
    Active (not blocked) members present on one reader's roster but missing from
    another get USERINFO + saved BIODATA on the missing reader only.

    Also: members on *no* reader who have a sale outbox row (pending/done) get
    ENROLL to all active doors — safety net when the first post-sale push failed.
    """
    from members.models import (
        Device,
        DeviceCommandLog,
        DevicePinUser,
        GymProfileSettings,
        Member,
        PendingSaleDeviceSync,
    )
    from members.utils.device_access import device_commands_live, push_member_access
    from members.utils.punch_ingest import member_has_active_membership

    gym = GymProfileSettings.load()
    if not gym.allow_push_fingerprint:
        return {'skipped_config': True, 'queued_members': 0, 'queued_commands': 0, 'dry_run': dry_run}

    devices = list(Device.objects.filter(is_active=True).order_by('serial_number'))
    if not devices:
        return {'skipped_config': False, 'queued_members': 0, 'queued_commands': 0, 'dry_run': dry_run}

    pins_by_sn = {
        d.serial_number: set(
            DevicePinUser.objects.filter(device_sn=d.serial_number).values_list('pin', flat=True)
        )
        for d in devices
    }
    roster_known = any(pins_by_sn.values())

    today = timezone.localdate()
    live = device_commands_live() and not dry_run
    queued_members = 0
    queued_commands = 0

    candidates = (
        Member.all_objects.filter(is_device_blocked=False)
        .exclude(phone__isnull=True)
        .exclude(phone='')
        .order_by('pk')
    )
    for member in candidates.iterator():
        if queued_members >= limit:
            break
        pin = member.terminal_pin
        if not pin:
            continue
        present_on = [sn for sn, pins in pins_by_sn.items() if pin in pins]
        if not present_on:
            # Zero-reader: only when a sale outbox exists (avoid enrolling entire gym).
            has_sale_sync = PendingSaleDeviceSync.objects.filter(
                member=member,
                status__in=[
                    PendingSaleDeviceSync.STATUS_PENDING,
                    PendingSaleDeviceSync.STATUS_DONE,
                ],
            ).exists()
            if not has_sale_sync:
                continue
            missing_devices = list(devices)
            zero_reader = True
        else:
            # Cross-door fill needs at least two doors and a known roster.
            if not roster_known or len(devices) < 2:
                continue
            missing_devices = [d for d in devices if pin not in pins_by_sn[d.serial_number]]
            if not missing_devices:
                continue
            zero_reader = False
        if not member_has_active_membership(member, today):
            continue

        queued_members += 1
        if not live:
            queued_commands += len(missing_devices)
            continue

        detail = (
            'auto: reconcile active member missing from all readers (sale sync)'
            if zero_reader
            else 'auto: reconcile active member missing from a reader'
        )
        log = DeviceCommandLog.objects.create(
            member=member,
            action=DeviceCommandLog.ACTION_ENROLL,
            status=DeviceCommandLog.STATUS_QUEUED,
            device_user_id=pin,
            detail=detail,
        )
        queued_commands += push_member_access(
            pin, member.name, log, devices=missing_devices, include_biodata=True,
        )

    return {
        'skipped_config': False,
        'queued_members': queued_members,
        'queued_commands': queued_commands,
        'dry_run': dry_run or not device_commands_live(),
    }


def reconcile_device_access(*, dry_run: bool = False) -> dict:
    blocked = reconcile_blocked_on_readers(dry_run=dry_run)
    missing = reconcile_missing_on_readers(dry_run=dry_run)
    return {'blocked': blocked, 'missing': missing}
