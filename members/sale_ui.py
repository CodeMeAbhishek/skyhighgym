"""Shared Renew sale UI copy / payment field order."""

from __future__ import annotations


_RENEW_GP_PAYMENT_TAIL = (
    'invoice_date',
    'payment_date',
    'rem_amount_due_date',
    'apply_taxes',
    'generate_invoice',
)


def renew_gp_payment_field_names() -> tuple[str, ...]:
    """Fields rendered in the GP payment block on renewal_form.html."""
    from members.forms import PAYMENT_METHOD_EXTRA_FIELD_NAMES

    seen: set[str] = set()
    names: list[str] = []
    for name in ('payment_method', *PAYMENT_METHOD_EXTRA_FIELD_NAMES, *_RENEW_GP_PAYMENT_TAIL):
        if name not in seen:
            seen.add(name)
            names.append(name)
    return tuple(names)


def member_sale_copy() -> dict[str, str]:
    """Labels for renewal_form.html (single Renew entry point)."""
    return {
        'page_title': 'Renew Membership',
        'heading': 'Renew Membership',
        'header_blurb': '',
        'program_section': 'Select Program to Renew',
        'program_section_icon': 'fa-sync-alt',
        'selection_help': (
            'Choose GP or PP. On GP you can also tick Add Personal Programme '
            'for both plans on one invoice.'
        ),
        'gp_card_description': 'Extend or renew an existing GP membership',
        'pp_card_description': 'Add a new PP membership or renew an existing one',
        'submit_label': 'Renew Membership',
        'submit_loading': 'Renewing…',
        'submit_icon': 'fa-sync-alt',
    }


def upgrade_sale_copy() -> dict[str, str]:
    """Labels for membership_upgrade_form.html (same sale sheet as renew/new)."""
    return {
        'page_title': 'Upgrade Plan',
        'heading': 'Upgrade Plan',
        'header_blurb': 'Move to a different package. Remaining value on the current plan is credited.',
        'submit_label': 'Upgrade membership',
        'submit_loading': 'Upgrading…',
        'submit_icon': 'fa-level-up-alt',
    }
