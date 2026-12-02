"""Shared Renew / Resale UI copy (one form, two entry points)."""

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


def member_sale_copy(is_resale: bool) -> dict[str, str]:
    """Labels for renewal_form.html — keep renew vs resale navigation distinct, form shared."""
    if is_resale:
        return {
            'page_title': 'Resale Plan',
            'heading': 'Resale Plan',
            'header_blurb': (
                'New sale on this member file (tagged as resale). Overlap rules match renew.'
            ),
            'program_section': 'Select Program for Resale',
            'program_section_icon': 'fa-retweet',
            'selection_help': (
                'Choose which program to sell on this member file. '
                'Payments are recorded as resale for reporting.'
            ),
            'gp_card_description': 'Sell a General Programme package on this member file',
            'pp_card_description': 'Sell or extend Personal Programme on this member file',
            'submit_label': 'Submit Resale',
            'submit_loading': 'Saving resale…',
            'submit_icon': 'fa-retweet',
        }
    return {
        'page_title': 'Renew Membership',
        'heading': 'Renew Membership',
        'header_blurb': '',
        'program_section': 'Select Program to Renew',
        'program_section_icon': 'fa-sync-alt',
        'selection_help': (
            'Choose which program to renew for this member. Active memberships will be extended, '
            'expired memberships will be renewed, and new memberships will be created.'
        ),
        'gp_card_description': 'Extend or renew an existing GP membership',
        'pp_card_description': 'Add a new PP membership or renew an existing one',
        'submit_label': 'Renew Membership',
        'submit_loading': 'Renewing…',
        'submit_icon': 'fa-sync-alt',
    }