"""Idempotent CRM bootstrap data (sources, statuses, settings defaults)."""

from __future__ import annotations


DEFAULT_SOURCES = [
    {'name': 'Walk-in', 'description': 'Customer walked into the gym'},
    {'name': 'Referral', 'description': 'Referred by existing member'},
    {'name': 'Social Media', 'description': 'Found through social media'},
    {'name': 'Website', 'description': 'Contacted through website'},
    {'name': 'Advertisement', 'description': 'Saw advertisement'},
    {'name': 'Phone Call', 'description': 'Called the gym directly'},
    {'name': 'Other', 'description': 'Other source'},
]

DEFAULT_STATUSES = [
    {'name': 'New', 'color': '#007bff', 'is_final': False, 'order': 1},
    {'name': 'Contacted', 'color': '#17a2b8', 'is_final': False, 'order': 2},
    {'name': 'Qualified', 'color': '#ffc107', 'is_final': False, 'order': 3},
    {'name': 'Proposal Sent', 'color': '#fd7e14', 'is_final': False, 'order': 4},
    {'name': 'Negotiation', 'color': '#6f42c1', 'is_final': False, 'order': 5},
    {'name': 'Converted', 'color': '#28a745', 'is_final': True, 'order': 6},
    {'name': 'Lost', 'color': '#dc3545', 'is_final': True, 'order': 7},
]


def ensure_crm_defaults(*, force_check: bool = False) -> dict:
    """
    Ensure default LeadSource / LeadStatus rows and CRMSettings defaults exist.

    Safe to call after migrate, setup_users, or when forms detect empty dropdowns.
    Returns counts of newly created rows.
    """
    from crm.models import CRMSettings, LeadSource, LeadStatus

    created = {'sources': 0, 'statuses': 0, 'settings_updated': False}

    if not force_check and LeadSource.objects.exists() and LeadStatus.objects.exists():
        # Still ensure settings defaults if missing
        settings = CRMSettings.get_settings()
        changed = False
        if not settings.default_lead_source_id:
            walk_in = LeadSource.objects.filter(name='Walk-in').first()
            if walk_in:
                settings.default_lead_source = walk_in
                changed = True
        if not settings.default_lead_status_id:
            new_status = LeadStatus.objects.filter(name='New').first()
            if new_status:
                settings.default_lead_status = new_status
                changed = True
        if changed:
            settings.save(update_fields=['default_lead_source', 'default_lead_status', 'updated_at'])
            created['settings_updated'] = True
        return created

    for source_data in DEFAULT_SOURCES:
        _, was_created = LeadSource.objects.get_or_create(
            name=source_data['name'],
            defaults={'description': source_data['description'], 'is_active': True},
        )
        if was_created:
            created['sources'] += 1

    for status_data in DEFAULT_STATUSES:
        _, was_created = LeadStatus.objects.get_or_create(
            name=status_data['name'],
            defaults={
                'color': status_data['color'],
                'is_final': status_data['is_final'],
                'order': status_data['order'],
            },
        )
        if was_created:
            created['statuses'] += 1

    settings = CRMSettings.get_settings()
    default_source = LeadSource.objects.filter(name='Walk-in').first()
    default_status = LeadStatus.objects.filter(name='New').first()
    changed = False
    if not settings.default_lead_source_id and default_source:
        settings.default_lead_source = default_source
        changed = True
    if not settings.default_lead_status_id and default_status:
        settings.default_lead_status = default_status
        changed = True
    if changed:
        settings.save()
        created['settings_updated'] = True

    return created
