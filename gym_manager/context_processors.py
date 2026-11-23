from django.conf import settings

from gym_manager.brand import brand_context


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
