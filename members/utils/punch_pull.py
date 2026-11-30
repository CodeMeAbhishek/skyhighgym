"""Pull queued punches from Fly ADMS into local Skyhigh (device stays on Fly)."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Optional

import requests
from django.conf import settings

from members.utils.punch_ingest import ingest_punch

logger = logging.getLogger(__name__)

_thread: Optional[threading.Thread] = None
_stop = threading.Event()

FLY_SYNC_CACHE_KEY = 'fly_punch_sync'
HEADER_DEVICE_CACHE_KEY = 'header_device_status'


def fly_pull_configured() -> bool:
    base = (getattr(settings, 'PUNCH_FLY_BASE_URL', '') or '').strip()
    token = (getattr(settings, 'PUNCH_WEBHOOK_TOKEN', '') or '').strip()
    enabled = getattr(settings, 'PUNCH_FLY_PULL_ENABLED', True)
    return bool(enabled and base and token)


def record_fly_sync(*, ok: bool, error: str | None = None) -> None:
    """Publish last Fly pull outcome for the header device strip (cache only)."""
    try:
        from django.core.cache import cache
        from django.utils import timezone

        cache.set(
            FLY_SYNC_CACHE_KEY,
            {
                'ok': bool(ok),
                'at': timezone.now().isoformat(),
                'error': (error or '')[:200] or None,
            },
            timeout=60 * 60 * 24,
        )
        cache.delete(HEADER_DEVICE_CACHE_KEY)
    except Exception:  # noqa: BLE001
        logger.debug('record_fly_sync failed', exc_info=True)


def pull_once(timeout: float = 15.0) -> dict[str, Any]:
    """
    Fetch pending punches from Fly, ingest into local DB, ACK on success.
    Returns summary dict.
    """
    if not fly_pull_configured():
        return {'ok': False, 'error': 'not configured', 'pulled': 0}

    base = (settings.PUNCH_FLY_BASE_URL or '').rstrip('/')
    token = settings.PUNCH_WEBHOOK_TOKEN
    headers = {'X-Punch-Token': token, 'Accept': 'application/json'}

    pending_url = f'{base}/gym/punches/pending?limit=500'
    resp = requests.get(pending_url, headers=headers, timeout=timeout)
    if resp.status_code != 200:
        logger.warning('Fly punch pull failed status=%s body=%s', resp.status_code, resp.text[:200])
        record_fly_sync(ok=False, error=f'status {resp.status_code}')
        return {'ok': False, 'error': f'status {resp.status_code}', 'pulled': 0}

    record_fly_sync(ok=True)
    data = resp.json() if resp.content else {}
    punches = data.get('punches') or []
    if not punches:
        return {'ok': True, 'pulled': 0, 'ingested': 0, 'acked': 0}

    ingested_ids: list[str] = []
    errors: list[str] = []
    for item in punches:
        if not isinstance(item, dict):
            continue
        punch_id = str(item.get('id') or '')
        try:
            ingest_punch(
                pin=item.get('pin') or '',
                punched_at=item.get('punched_at') or '',
                device_sn=item.get('device_sn') or item.get('sn') or '',
                status=item.get('status', 0),
                verify_type=item.get('verify_type', 0),
                raw_line=item.get('raw_line') or '',
                source_event_id=punch_id,
            )
            if punch_id:
                ingested_ids.append(punch_id)
        except Exception as exc:  # noqa: BLE001
            logger.exception('Failed ingesting Fly punch id=%s', punch_id)
            errors.append(f'{punch_id}: {exc}')

    acked = 0
    if ingested_ids:
        ack_url = f'{base}/gym/punches/ack'
        ack_resp = requests.post(
            ack_url,
            headers={**headers, 'Content-Type': 'application/json'},
            json={'ids': ingested_ids},
            timeout=timeout,
        )
        if ack_resp.status_code == 200:
            acked = (ack_resp.json() or {}).get('removed', 0)
        else:
            logger.warning('Fly punch ACK failed status=%s', ack_resp.status_code)

    return {
        'ok': not errors,
        'pulled': len(punches),
        'ingested': len(ingested_ids),
        'acked': acked,
        'errors': errors,
    }


def _loop() -> None:
    interval = max(2, int(getattr(settings, 'PUNCH_FLY_PULL_INTERVAL_SECONDS', 5) or 5))
    logger.info('Fly punch puller started interval=%ss base=%s', interval, settings.PUNCH_FLY_BASE_URL)
    fail_streak = 0
    while not _stop.is_set():
        try:
            result = pull_once()
            if fail_streak:
                logger.info('Fly punch pull recovered after %s failed attempt(s)', fail_streak)
            fail_streak = 0
            if result.get('ok') is False and result.get('error') != 'not configured':
                # Non-network failure already recorded inside pull_once when status ≠ 200.
                pass
            if result.get('pulled'):
                logger.info('Fly punch pull result=%s', result)
            wait = interval
        except requests.exceptions.RequestException as exc:
            fail_streak += 1
            record_fly_sync(ok=False, error=exc.__class__.__name__)
            # Avoid flooding runserver with full tracebacks on transient network blips.
            if fail_streak == 1 or fail_streak % 12 == 0:
                logger.warning(
                    'Fly punch pull unreachable (%s fails): %s',
                    fail_streak,
                    exc.__class__.__name__,
                )
            # Back off while Fly / network is down (cap ~60s).
            wait = min(60, interval * min(fail_streak, 12))
        except Exception as exc:  # noqa: BLE001
            fail_streak += 1
            record_fly_sync(ok=False, error=exc.__class__.__name__)
            logger.exception('Fly punch pull loop error')
            wait = min(60, interval * min(fail_streak, 12))
        _stop.wait(wait)


def start_background_puller() -> bool:
    """Start daemon thread if configured. Safe to call multiple times."""
    global _thread
    if not fly_pull_configured():
        return False
    if _thread and _thread.is_alive():
        return True
    _stop.clear()
    _thread = threading.Thread(target=_loop, name='fly-punch-pull', daemon=True)
    _thread.start()
    return True


def stop_background_puller() -> None:
    _stop.set()
