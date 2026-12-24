"""
Notification SSOT — Config masters × Gym Details notify_* events.

Configuration (masters):
  allow_sms, allow_email, allow_owner_email, allow_owner_login_email

Gym Details (per-event):
  notify_new_member, notify_payment_received, notify_membership_expiry

Birthday and due-reminder SMS always send (SMS_LIVE / TextBee still apply).
The automatic attendance follow-up SMS also ignores Allow SMS.
The Need follow-up desk button still uses Allow SMS.
Birthday and due-reminder member email always send (mail backend still applies).
Allow SMS / Allow Email and Gym Details due flags do not stop those messages.
Payment, welcome, and thank-you email still need Allow Email and notify_*.
Owner digest stays gated by Allow Owner Email and notify_*, and is recorded on Email Report rather than gym Gmail.

Delivery allowlist (SMS only) stays in ``member_sms.phone_allowed_for_sms``.
Desk-ops staff gates stay in ``gym_config.gym_config_allows`` — do not mix.

All auto member/owner notify paths must call these helpers instead of reading
``GymProfileSettings`` flags ad hoc.
"""

from __future__ import annotations

import logging
from typing import Literal

logger = logging.getLogger(__name__)

# Events used by notify_after_sale / due / birthday / login
Event = Literal[
    'new_member',
    'payment',
    'expiry',
    'birthday',
    'thank_you',
    'login',
]

# Map SMS template kinds → notify events
SMS_KIND_TO_EVENT = {
    'new': 'new_member',
    'renew': 'payment',
    'upgrade': 'payment',
    'balance': 'payment',  # collect dues / rem clear
    'thank_you': 'thank_you',
    'due': 'expiry',
    'birthday': 'birthday',
    'followup': None,
}

# Always-on member SMS/email: birthday + due reminders.
ALWAYS_ON_SMS_EVENTS = frozenset({'birthday', 'expiry'})
ALWAYS_ON_EMAIL_EVENTS = frozenset({'birthday', 'expiry'})


def _profile():
    from members.models import GymProfileSettings

    return GymProfileSettings.load()


def notify_event_enabled(event: Event) -> bool:
    """
    Per-event Gym Details fine gate.
    thank_you follows new_member; birthday has no notify_* (master-only).
    login is not checked here — use owner_login_email_allowed().
    """
    if event == 'login':
        return True
    if event in ('birthday',):
        return True
    try:
        profile = _profile()
    except Exception:
        logger.exception('notify_event_enabled: profile load failed')
        return False

    if event == 'new_member' or event == 'thank_you':
        return bool(profile.notify_new_member)
    if event == 'payment':
        return bool(profile.notify_payment_received)
    if event == 'expiry':
        return bool(profile.notify_membership_expiry)
    return False


def member_sms_allowed(event: Event | None = None) -> bool:
    """Config allow_sms, and notify_* when ``event`` is provided.

    Birthday and due-reminder SMS ignore Allow SMS and Gym Details expiry.
    """
    if event in ALWAYS_ON_SMS_EVENTS:
        return True
    try:
        if not bool(_profile().allow_sms):
            return False
    except Exception:
        logger.exception('member_sms_allowed: profile load failed')
        return False
    if event is None:
        return True
    return notify_event_enabled(event)


def member_email_allowed(event: Event) -> bool:
    """Config allow_email ∧ Gym Details notify_* for the event.

    Birthday and due-reminder member email ignore Allow Email and Gym Details expiry.
    """
    if event in ALWAYS_ON_EMAIL_EVENTS:
        return True
    try:
        if not bool(_profile().allow_email):
            return False
    except Exception:
        logger.exception('member_email_allowed: profile load failed')
        return False
    return notify_event_enabled(event)


def owner_email_allowed(event: Event) -> bool:
    """
    Config allow_owner_email ∧ notify_* for business events.
    For login alerts use ``owner_login_email_allowed`` instead.
    """
    if event == 'login':
        return owner_login_email_allowed()
    try:
        if not bool(_profile().allow_owner_email):
            return False
    except Exception:
        logger.exception('owner_email_allowed: profile load failed')
        return False
    return notify_event_enabled(event)


def owner_login_email_allowed() -> bool:
    """Config allow_owner_login_email only. Fail closed on load errors."""
    try:
        return bool(_profile().allow_owner_login_email)
    except Exception:
        logger.exception('owner_login_email_allowed: profile load failed')
        return False


def member_sms_allowed_for_kind(kind: str) -> bool:
    """Convenience: SMS template kind → event gate."""
    event = SMS_KIND_TO_EVENT.get(kind)
    if event is None:
        return member_sms_allowed(None)
    return member_sms_allowed(event)
