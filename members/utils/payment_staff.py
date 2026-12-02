"""Helpers for payment creator (staff) attribution."""

from __future__ import annotations

from typing import Any, Optional


def assign_payment_creator(payment, user) -> Any:
    """Stamp ``created_by`` when ``user`` is an authenticated auth user."""
    if user is None:
        return payment
    if not getattr(user, 'is_authenticated', True):
        return payment
    if not getattr(user, 'pk', None):
        return payment
    payment.created_by = user
    return payment


def payment_staff_label(user) -> str:
    """Display name for staff columns / invoice Received by / exports."""
    if user is None:
        return ''
    full = (user.get_full_name() or '').strip() if hasattr(user, 'get_full_name') else ''
    if full:
        return full
    if hasattr(user, 'get_username'):
        return (user.get_username() or '').strip()
    return (getattr(user, 'username', None) or '').strip()


def payment_staff_label_from_payment(payment) -> str:
    if payment is None:
        return ''
    return payment_staff_label(getattr(payment, 'created_by', None))
