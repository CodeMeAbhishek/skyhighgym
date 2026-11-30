"""Shared package category grouping for Resale / Renew / Upgrade pickers."""
from __future__ import annotations

from .models import MembershipPackage


def packages_by_category(queryset=None, selected_id=None):
    """Return list of {key, label, packages, has_selected} for `_package_category_picker.html`."""
    if queryset is None:
        queryset = MembershipPackage.objects.filter(is_active=True).order_by(
            'sort_order', 'name'
        )
    packages = list(queryset)
    by_key = {key: [] for key, _ in MembershipPackage.CATEGORY_CHOICES}
    for pkg in packages:
        key = pkg.category or MembershipPackage.CATEGORY_GENERAL
        if key not in by_key:
            by_key[key] = []
        by_key[key].append(pkg)

    selected = str(selected_id) if selected_id not in (None, '') else None
    rows = []
    for key, label in MembershipPackage.CATEGORY_CHOICES:
        pkgs = by_key.get(key) or []
        if not pkgs:
            continue
        has_selected = bool(
            selected
            and any(str(p.pk) == selected for p in pkgs)
        )
        rows.append(
            {
                'key': key,
                'label': label,
                'packages': pkgs,
                'has_selected': has_selected,
            }
        )
    return rows
