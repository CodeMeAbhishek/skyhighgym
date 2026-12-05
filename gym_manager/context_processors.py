from django.conf import settings

from gym_manager.brand import brand_context

# Recent punch activity window for "Device Online" (last ATTLOG seen within this window).
HEADER_DEVICE_ONLINE_SECONDS = 15 * 60
HEADER_DEVICE_CACHE_KEY = 'header_device_status'


def gym_brand(request):
    """Expose brand settings to all templates as `gym`."""
    try:
        from members.utils.whatsapp import whatsapp_api_ready
        wa_ready = whatsapp_api_ready()
    except Exception:
        wa_ready = False
    return {
        'gym': brand_context(),
        'member_photos_enabled': bool(getattr(settings, 'MEMBER_PHOTOS_ENABLED', False)),
        'whatsapp_api_ready': wa_ready,
    }


def _parse_iso_dt(value):
    if not value:
        return None
    try:
        from django.utils.dateparse import parse_datetime

        dt = parse_datetime(str(value))
        if dt is None:
            return None
        from django.utils import timezone

        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.get_current_timezone())
        return dt
    except Exception:
        return None


def header_profile(request):
    """Device status rows for the top-bar profile hover menu.

    Shows each active Device (up to 4) with its last punch time. A device is
    'online' when a punch was recorded within HEADER_DEVICE_ONLINE_SECONDS.
    Both eSSL X2008 terminals push directly via cloud ADMS; no Fly pull.
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}

    try:
        from members.utils.owner_export import can_manage_gym_settings

        # Device status is owner-only (matches Setting → Door access).
        if not can_manage_gym_settings(user):
            return {'header_devices': []}
    except Exception:
        return {'header_devices': []}

    try:
        from datetime import timedelta

        from django.core.cache import cache
        from django.utils import timezone

        from members.models import Device

        cached = cache.get(HEADER_DEVICE_CACHE_KEY)
        if cached is not None:
            return {'header_devices': cached}

        now = timezone.now()
        online_after = now - timedelta(seconds=HEADER_DEVICE_ONLINE_SECONDS)

        role_labels = ('P', 'S', 'T', 'Q')
        rows = []
        devices = list(
            Device.objects.filter(is_active=True).order_by('name', 'serial_number')[:4]
        )
        for idx, device in enumerate(devices):
            last_seen = device.last_seen_at
            recent_punch = bool(last_seen and last_seen >= online_after)
            fallback = role_labels[idx] if idx < len(role_labels) else str(idx + 1)
            role = device.header_role(fallback=fallback)

            if recent_punch:
                state = 'online'
                label = f'Device Online ({role})'
            else:
                state = 'quiet'
                label = f'No recent punch ({role})'

            rows.append({
                'role': role,
                'state': state,
                'online': state == 'online',
                'label': label,
                'last_seen': last_seen,
                'stamp_caption': 'Last punch' if last_seen else 'Never seen',
                'name': (device.name or '').strip() or device.serial_number,
            })
        cache.set(HEADER_DEVICE_CACHE_KEY, rows, 60)
        return {'header_devices': rows}
    except Exception:
        return {'header_devices': []}


def backup_status(request):
    """Expose whether a cloud backup is due (never taken, or older than 7 days)."""
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}

    # NOTE: Do not send CRM digests here. Email in a context processor blocks the
    # Gunicorn worker (WORKER TIMEOUT / SIGKILL → 502 on Render Free). Run digests
    # via: python manage.py ... or a scheduled job, not on every page load.

    try:
        from datetime import timedelta

        from django.core.cache import cache
        from django.utils import timezone

        from members.models import BackupEvent

        cached = cache.get('backup_status_banner')
        if cached is not None:
            return cached

        latest = BackupEvent.objects.order_by('-sent_at').first()
        last_sent = latest.sent_at if latest else None
        overdue = True
        if last_sent:
            overdue = last_sent < (timezone.now() - timedelta(days=7))
        result = {
            'backup_overdue': overdue,
            'last_backup_sent': last_sent,
        }
        # 10 minutes — avoids a Mumbai round-trip on every authenticated page
        cache.set('backup_status_banner', result, 600)
        return result
    except Exception:
        return {
            'backup_overdue': False,
            'last_backup_sent': None,
        }
