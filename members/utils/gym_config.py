"""Gym Configuration allow_* helpers.

Configuration switches limit **desk staff**. Gym owners (and developer
accounts treated as owners for ops) always have full operational access;
Access Control still decides which *staff roles* may act when a switch is on.
"""

from __future__ import annotations

# Desk operations gated by Configuration for staff only.
STAFF_GATED_FLAGS = frozenset({
    'allow_edit_member_profile',
    'allow_delete_membership',
    'allow_transfer_membership',
    'allow_upgrade_membership',
    'allow_freeze_membership',
    'allow_addon_days',
    'allow_delete_enquiry',
    'allow_change_package_start_date',
    'allow_back_date_invoice',
    'allow_referral',
    'allow_member_search_in_attendance',
})


def gym_config_allows(user, flag: str) -> bool:
    """Return whether ``flag`` permits this user to use the operation.

    Owners always True for staff-gated flags. System flags (e.g. push / GST)
    are not routed through this helper — they apply gym-wide.
    """
    from members.utils.owner_export import is_gym_owner_exporter

    if flag in STAFF_GATED_FLAGS and is_gym_owner_exporter(user):
        return True

    if flag == 'allow_freeze_membership':
        from members.models import MembershipSettings

        return bool(MembershipSettings.load().allow_freeze_membership)

    from members.models import GymProfileSettings

    return bool(getattr(GymProfileSettings.load(), flag, False))
