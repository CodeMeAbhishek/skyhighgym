"""Helpers for Device registry and DeviceUserMapping."""

from __future__ import annotations

from typing import Optional

from django.db import transaction
from django.utils import timezone

from members.models import Device, DeviceUserMapping, Member
from members.utils.phone import phone_lookup_candidates, terminal_pin


def member_reader_pin(member: Member) -> str:
    """Door User ID / ATTLOG PIN for ADMS commands (not Reg No).

    Order: ``Member.client_id`` → active ``DeviceUserMapping.device_user_id`` →
    10-digit phone. Phone stays E.164 in DB; reader always gets digits.
    """
    cid = (getattr(member, 'client_id', None) or '').strip()
    if cid:
        return cid
    mapping = (
        DeviceUserMapping.objects.filter(member_id=member.pk, is_active=True)
        .exclude(device_user_id='')
        .order_by('-updated_at')
        .values_list('device_user_id', flat=True)
        .first()
    )
    if mapping:
        return str(mapping).strip()
    try:
        return terminal_pin(member.phone) or ''
    except (TypeError, ValueError):
        return ''


def upsert_device_from_sn(serial_number: str, *, touch_seen: bool = True) -> Optional[Device]:
    """Create or update a Device row from an ATTLOG serial (no live device commands)."""
    sn = (serial_number or '').strip()[:100]
    if not sn:
        return None
    defaults = {
        'name': sn,
        'is_active': True,
    }
    if touch_seen:
        defaults['last_seen_at'] = timezone.now()
    device, created = Device.objects.get_or_create(
        serial_number=sn,
        defaults=defaults,
    )
    if not created and touch_seen:
        Device.objects.filter(pk=device.pk).update(last_seen_at=timezone.now())
        device.last_seen_at = timezone.now()
    return device


def find_mapping_by_pin(pin: str) -> Optional[DeviceUserMapping]:
    """Active DeviceUserMapping for an ATTLOG PIN (tries digit/E.164 candidates)."""
    for candidate in phone_lookup_candidates(pin):
        # Prefer exact PIN match on device_user_id (usually 10 digits).
        mapping = (
            DeviceUserMapping.objects.filter(
                device_user_id=candidate,
                is_active=True,
                member__isnull=False,
            )
            .select_related('member')
            .first()
        )
        if mapping:
            return mapping
        # Also try terminal_pin form of candidate if it was E.164-ish digits.
        try:
            pin10 = terminal_pin(candidate)
        except ValueError:
            pin10 = None
        if pin10 and pin10 != candidate:
            mapping = (
                DeviceUserMapping.objects.filter(
                    device_user_id=pin10,
                    is_active=True,
                    member__isnull=False,
                )
                .select_related('member')
                .first()
            )
            if mapping:
                return mapping
    return None


@transaction.atomic
def ensure_member_device_mapping(
    member: Member,
    *,
    device_user_id: Optional[str] = None,
    device: Optional[Device] = None,
    source: str = DeviceUserMapping.SOURCE_MANUAL_LINK,
    user=None,
    activate: bool = True,
) -> Optional[DeviceUserMapping]:
    """
    Create or reactivate an active mapping for member + PIN.

    Does not modify Member.phone. Returns None if no valid PIN can be derived.
    """
    # Reader User ID is Member.client_id (unique); phone is legacy fallback only.
    pin = (device_user_id or '').strip() or (member.client_id or '').strip()
    if not pin:
        try:
            pin = terminal_pin(member.phone) or ''
        except ValueError:
            pin = ''
    if not pin:
        return None

    # Deactivate conflicting active mappings for this PIN (other members).
    DeviceUserMapping.objects.filter(
        device_user_id=pin,
        is_active=True,
    ).exclude(member_id=member.pk).update(is_active=False)

    existing = (
        DeviceUserMapping.objects.filter(
            device_user_id=pin,
            member_id=member.pk,
        )
        .order_by('-is_active', '-updated_at')
        .first()
    )
    now = timezone.now()
    if existing:
        existing.device = device if device is not None else existing.device
        existing.is_active = activate
        existing.mapping_source = source
        existing.linked_by = user
        existing.linked_at = now
        existing.save(
            update_fields=[
                'device',
                'is_active',
                'mapping_source',
                'linked_by',
                'linked_at',
                'updated_at',
            ]
        )
        return existing

    return DeviceUserMapping.objects.create(
        device=device,
        member=member,
        device_user_id=pin,
        mapping_source=source,
        is_active=activate,
        linked_by=user,
        linked_at=now,
    )
