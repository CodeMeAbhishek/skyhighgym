"""Package rack/base pricing helpers (GymOWl-aligned).

Rack = list / MRP (prefill + catalogue Price).
Base = minimum authorized sell price (hard floor after discount).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional


ZERO = Decimal('0.00')


def as_money(value) -> Decimal:
    if value is None or value == '':
        return ZERO
    return Decimal(str(value)).quantize(Decimal('0.01'))


def package_list_price(package) -> Decimal:
    """Suggested / list amount when selling (rack)."""
    if package is None:
        return ZERO
    rack = getattr(package, 'rack_rate', None)
    if rack is not None:
        return as_money(rack)
    return as_money(getattr(package, 'base_rate', None))


def package_floor_price(package) -> Decimal:
    """Minimum net package charge after discount (base)."""
    if package is None:
        return ZERO
    return as_money(getattr(package, 'base_rate', None))


def net_after_discount(list_total, discount) -> Decimal:
    return max(ZERO, as_money(list_total) - as_money(discount))


def floor_violation_message(floor: Decimal) -> str:
    return (
        f'Cannot sell below the package minimum of ₹{as_money(floor)}. '
        'Reduce the discount or raise the charged amount.'
    )


def assert_above_floor(
    *,
    list_total: Optional[Decimal] = None,
    discount=None,
    net_amount: Optional[Decimal] = None,
    floor: Decimal,
) -> Optional[str]:
    """Return an error message if net charged amount is below floor, else None.

    Prefer explicit ``net_amount`` when provided; otherwise use list − discount.
    """
    floor = as_money(floor)
    if floor <= ZERO:
        return None
    if net_amount is not None:
        net = as_money(net_amount)
    elif list_total is not None:
        net = net_after_discount(list_total, discount)
    else:
        return None
    if net < floor:
        return floor_violation_message(floor)
    return None
