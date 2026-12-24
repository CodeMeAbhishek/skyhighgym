"""
Public invoice share links for payment SMS (view/download without login).

SSOT for document content remains `_build_invoice_context` + shared invoice templates.
This module only issues/resolves tokens and absolute URLs.
"""
from __future__ import annotations

import logging
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from django.conf import settings
from django.db.models import F
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)

_DEFAULT_SHARE_BASE = 'https://invoice.skyhighgym.fitness'


def invoice_share_days() -> int:
    try:
        days = int(getattr(settings, 'INVOICE_SHARE_DAYS', 7) or 7)
    except (TypeError, ValueError):
        days = 7
    return max(1, days)


def invoice_share_base_url() -> str:
    """
    Absolute HTTPS base for invoice SMS links (no trailing slash).

    Prefers INVOICE_SHARE_BASE_URL (dedicated host), then PUBLIC_SITE_URL / SITE_URL.
    Default: https://invoice.skyhighgym.fitness
    """
    raw = (getattr(settings, 'INVOICE_SHARE_BASE_URL', None) or '').strip().rstrip('/')
    if raw:
        return raw
    for key in ('PUBLIC_SITE_URL', 'SITE_URL'):
        fallback = (getattr(settings, key, None) or '').strip().rstrip('/')
        if fallback:
            return fallback
    return _DEFAULT_SHARE_BASE


def public_site_base_url() -> str:
    """Alias for invoice share base (SMS absolute URLs)."""
    return invoice_share_base_url()


def invoice_share_hostname() -> str:
    """Hostname of the invoice share base (lowercase, no port). Empty if unset/invalid."""
    base = invoice_share_base_url()
    try:
        host = (urlparse(base).hostname or '').strip().lower()
    except Exception:
        return ''
    return host


def _new_token_value() -> str:
    # urlsafe ~43 chars for 32 bytes; CharField(64) leaves headroom
    return secrets.token_urlsafe(32)


def issue_invoice_share_url(payment, *, days: int | None = None) -> str:
    """
    Create or refresh an active share token for this payment; return absolute URL.

    Soft callers should catch exceptions — sale SMS must not fail if issue fails.
    """
    from members.models import InvoiceShareToken

    if payment is None or not getattr(payment, 'pk', None):
        raise ValueError('payment required')

    ttl = invoice_share_days() if days is None else max(1, int(days))
    expires_at = timezone.now() + timedelta(days=ttl)

    existing = (
        InvoiceShareToken.objects.filter(
            payment_id=payment.pk,
            revoked_at__isnull=True,
            expires_at__gte=timezone.now(),
        )
        .order_by('-created_at')
        .first()
    )
    if existing is not None:
        # Refresh expiry so a re-sent SMS keeps a usable window
        InvoiceShareToken.objects.filter(pk=existing.pk).update(expires_at=expires_at)
        existing.expires_at = expires_at
        token = existing.token
    else:
        created = False
        token = _new_token_value()
        for _ in range(3):
            try:
                InvoiceShareToken.objects.create(
                    payment_id=payment.pk,
                    token=token,
                    expires_at=expires_at,
                )
                created = True
                break
            except Exception:
                token = _new_token_value()
        if not created:
            raise RuntimeError('could not create invoice share token')

    path = reverse('invoice_share_view', kwargs={'token': token})
    return f'{invoice_share_base_url()}{path}'


def resolve_invoice_share(token: str):
    """
    Return active InvoiceShareToken for a public request, or None.

    Does not bump access counters — caller records access after a successful render.
    """
    from members.models import InvoiceShareToken

    raw = (token or '').strip()
    if not raw or len(raw) > 64:
        return None
    row = (
        InvoiceShareToken.objects.select_related(
            'payment',
            'payment__member',
            'payment__period',
            'payment__period__package',
        )
        .filter(token=raw)
        .first()
    )
    if row is None or not row.is_active:
        return None
    member = getattr(getattr(row, 'payment', None), 'member', None)
    if member is not None and getattr(member, 'is_hidden', False):
        return None
    return row


def record_invoice_share_access(share) -> None:
    """Bump access_count / last_accessed_at (best-effort)."""
    from members.models import InvoiceShareToken

    if share is None or not getattr(share, 'pk', None):
        return
    try:
        InvoiceShareToken.objects.filter(pk=share.pk).update(
            access_count=F('access_count') + 1,
            last_accessed_at=timezone.now(),
        )
    except Exception:
        logger.exception('invoice share access bump failed token_id=%s', share.pk)
