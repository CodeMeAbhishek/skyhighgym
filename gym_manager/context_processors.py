from django.conf import settings

from gym_manager.brand import brand_context

# Recent punch activity window for "Device Online" (not ADMS heartbeat — Fly has no devices API).
HEADER_DEVICE_ONLINE_SECONDS = 15 * 60
HEADER_DEVICE_CACHE_KEY = 'header_device_status'
FLY_SYNC_CACHE_KEY = 'fly_punch_sync'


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
    """Device / sync status rows for the top-bar profile hover menu.

    GymOWl uses server ``device_status[].status`` + ``LastPing``. SHG has no Fly
    device-heartbeat API, so we combine:
    - Fly pull reachability (sync), and
    - local punch ``Device.last_seen_at`` (activity).
    Quiet devices are not labelled Offline.
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}

    try:
        from datetime import timedelta

        from django.core.cache import cache
        from django.utils import timezone

        from members.models import Device
        from members.utils.punch_pull import fly_pull_configured

        cached = cache.get(HEADER_DEVICE_CACHE_KEY)
        if cached is not None:
            return {'header_devices': cached}

        now = timezone.now()
        online_after = now - timedelta(seconds=HEADER_DEVICE_ONLINE_SECONDS)
        sync = cache.get(FLY_SYNC_CACHE_KEY)
        sync_at = _parse_iso_dt((sync or {}).get('at')) if isinstance(sync, dict) else None
        sync_ok = bool(sync.get('ok')) if isinstance(sync, dict) else None
        pull_enabled = fly_pull_configured()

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

            if pull_enabled and sync_ok is False:
                state = 'sync_down'
                label = f'Sync unreachable ({role})'
                stamp = sync_at or last_seen
                stamp_caption = 'Last sync attempt' if sync_at else 'Last punch'
            elif recent_punch:
                state = 'online'
                label = f'Device Online ({role})'
                stamp = last_seen
                stamp_caption = 'Last punch'
            else:
                state = 'quiet'
                label = f'No recent punch ({role})'
                stamp = last_seen
                stamp_caption = 'Last punch' if last_seen else 'Never seen'

            rows.append({
                'role': role,
                'state': state,
                'online': state == 'online',
                'label': label,
                'last_seen': stamp,
                'stamp_caption': stamp_caption,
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
