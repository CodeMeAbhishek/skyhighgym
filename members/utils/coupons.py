"""Coupon validation and payment discount helpers."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.utils import timezone

from members.models import Coupon


def normalize_coupon_code(code: str) -> str:
    return (code or '').strip().upper()


def get_usable_coupon(code: str) -> Coupon:
    """Return an active, non-exhausted coupon or raise ValidationError."""
    normalized = normalize_coupon_code(code)
    if not normalized:
        raise ValidationError('Enter a coupon code.')

    coupon = Coupon.objects.filter(code__iexact=normalized).first()
    if not coupon:
        raise ValidationError('Coupon code not found.')

    coupon.refresh_expired_status(save=True)
    coupon.refresh_from_db(fields=['status'])

    if coupon.status == Coupon.STATUS_DEACTIVATED:
        raise ValidationError('This coupon is deactivated.')
    if coupon.status == Coupon.STATUS_EXPIRED or coupon.valid_until < timezone.now().date():
        raise ValidationError('This coupon has expired.')
    if coupon.status != Coupon.STATUS_ACTIVE:
        raise ValidationError('This coupon cannot be used.')
    if coupon.remaining_redemptions() <= 0:
        raise ValidationError('This coupon has no remaining uses.')
    return coupon


def compute_discount(coupon: Coupon, amount) -> Decimal:
    """Discount to subtract from amount (never exceeds amount)."""
    try:
        base = Decimal(str(amount or 0))
    except Exception as exc:  # noqa: BLE001
        raise ValidationError('Invalid amount for coupon.') from exc
    if base <= 0:
        raise ValidationError('Amount must be greater than zero to apply a coupon.')

    value = Decimal(str(coupon.value or 0))
    if value <= 0:
        raise ValidationError('Coupon discount value is invalid.')

    if coupon.discount_type == Coupon.DISCOUNT_PERCENTAGE:
        if value > Decimal('100'):
            raise ValidationError('Percentage coupon cannot exceed 100%.')
        discount = (base * value / Decimal('100')).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
    else:
        discount = value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    if discount > base:
        discount = base
    return discount


def apply_coupon_to_amounts(coupon: Coupon, amount, rem_amount=None):
    """
    Return (new_amount, new_rem_amount, discount).
    Treats `amount` as pre-discount payable.
    """
    discount = compute_discount(coupon, amount)
    new_amount = (Decimal(str(amount)) - discount).quantize(
        Decimal('0.01'), rounding=ROUND_HALF_UP
    )
    if rem_amount in (None, ''):
        new_rem = rem_amount
    else:
        rem = Decimal(str(rem_amount or 0))
        # Keep outstanding within the new payable when possible
        new_rem = min(rem, new_amount)
        if new_rem < 0:
            new_rem = Decimal('0')
    return new_amount, new_rem, discount


def stamp_payment_coupon(payment, coupon: Coupon, discount: Decimal) -> None:
    """Attach coupon fields on a PaymentHistory instance (caller saves)."""
    payment.coupon = coupon
    payment.coupon_code = coupon.code
    payment.discount_amount = discount
