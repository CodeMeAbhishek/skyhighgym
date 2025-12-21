"""
Centralized membership status utilities for consistent logic across all pages.
"""
from django.utils import timezone
from django.db.models import Q, OuterRef, Subquery, Exists, Case, When, Value, BooleanField
from datetime import timedelta
from dateutil.relativedelta import relativedelta


def get_membership_status_data(member):
    """
    Get comprehensive membership status data for a member.
    Returns a dictionary with all membership information needed for display.
    """
    today = timezone.now().date()
    
    # Get current active memberships (today between start_date and end_date, excluding transferred)
    current_gp = member.memberships.filter(
        membership_type='Gym',
        program_type='GP',
        start_date__lte=today,
        end_date__gte=today,
        transferred_to__isnull=True
    ).order_by('end_date')
    
    current_pp = member.memberships.filter(
        membership_type='Personal Programme',
        program_type='PP',
        start_date__lte=today,
        end_date__gte=today,
        transferred_to__isnull=True
    ).order_by('end_date')
    
    # Get future memberships (start_date > today, excluding transferred)
    future_gp = member.memberships.filter(
        membership_type='Gym',
        program_type='GP',
        start_date__gt=today,
        transferred_to__isnull=True
    ).order_by('start_date')
    
    future_pp = member.memberships.filter(
        membership_type='Personal Programme',
        program_type='PP',
        start_date__gt=today,
        transferred_to__isnull=True
    ).order_by('start_date')
    
    # Get expired memberships (end_date < today OR transferred)
    expired_gp = member.memberships.filter(
        membership_type='Gym',
        program_type='GP'
    ).filter(
        Q(end_date__lt=today) | Q(transferred_to__isnull=False)
    ).order_by('-end_date')
    
    expired_pp = member.memberships.filter(
        membership_type='Personal Programme',
        program_type='PP'
    ).filter(
        Q(end_date__lt=today) | Q(transferred_to__isnull=False)
    ).order_by('-end_date')
    
    # Get latest memberships of each type
    latest_gp = member.memberships.filter(
        membership_type='Gym',
        program_type='GP'
    ).order_by('-end_date', '-start_date').first()
    
    latest_pp = member.memberships.filter(
        membership_type='Personal Programme',
        program_type='PP'
    ).order_by('-end_date', '-start_date').first()
    
    latest_any = member.memberships.order_by('-end_date', '-start_date').first()
    
    # Combine active and future memberships
    active_gp_list = list(current_gp) + list(future_gp)
    active_pp_list = list(current_pp) + list(future_pp)
    
    # Mark memberships with is_current flag
    for m in active_gp_list:
        m.is_current = m in current_gp
    for m in active_pp_list:
        m.is_current = m in current_pp
    
    return {
        'current_gp': list(current_gp),
        'current_pp': list(current_pp),
        'future_gp': list(future_gp),
        'future_pp': list(future_pp),
        'active_gp': active_gp_list,
        'active_pp': active_pp_list,
        'expired_gp': list(expired_gp),
        'expired_pp': list(expired_pp),
        'latest_gp': latest_gp,
        'latest_pp': latest_pp,
        'latest_any': latest_any,
        'has_active_any': bool(active_gp_list or active_pp_list),
        'has_current_any': bool(current_gp.exists() or current_pp.exists()),
        'has_future_any': bool(future_gp.exists() or future_pp.exists()),
        'has_expired_any': bool(expired_gp.exists() or expired_pp.exists()),
        'latest_expired_gp': expired_gp.first(),
        'latest_expired_pp': expired_pp.first(),
    }


def get_member_list_annotations():
    """
    Get queryset annotations for member list views.
    Returns annotations that can be applied to Member querysets.
    """
    from .models import MemberMembership
    today = timezone.now().date()
    
    # Any-type membership logic (independent of GP/PP and Gym/PP types)
    # Exclude transferred memberships from current/future
    any_current_or_future_qs = MemberMembership.objects.filter(
        member=OuterRef('pk'),
        end_date__gte=today,
        transferred_to__isnull=True
    )
    
    any_past_qs = MemberMembership.objects.filter(
        member=OuterRef('pk'),
    ).filter(
        Q(end_date__lt=today) | Q(transferred_to__isnull=False)
    )
    
    latest_past_end_any = MemberMembership.objects.filter(
        member=OuterRef('pk'),
    ).filter(
        Q(end_date__lt=today) | Q(transferred_to__isnull=False)
    ).order_by('-end_date').values('end_date')[:1]
    
    
    # Nearest expiring date: get the earliest end_date that is >= today
    nearest_expiring_date = MemberMembership.objects.filter(
        member=OuterRef('pk'),
        end_date__gte=today
    ).order_by('end_date').values('end_date')[:1]
    
    return {
        'has_current_or_future_any': Exists(any_current_or_future_qs),
        'has_past_any': Exists(any_past_qs),
        'latest_past_end_any': Subquery(latest_past_end_any),
        'nearest_expiring_date': Subquery(nearest_expiring_date),
    }


def get_status_badge_html(membership):
    """
    Get HTML badge for a membership status.
    """
    if not membership:
        return '<span class="badge bg-secondary">N/A</span>'
    
    status = membership.get_status()
    today = timezone.now().date()
    
    if status == "Active":
        days_remaining = (membership.end_date - today).days
        if days_remaining <= 7:
            return f'<span class="badge bg-warning text-dark">Expiring Soon ({days_remaining} days)</span>'
        else:
            return '<span class="badge bg-success">Active</span>'
    elif status == "Expiring Soon":
        days_remaining = (membership.end_date - today).days
        return f'<span class="badge bg-warning text-dark">Expiring Soon ({days_remaining} days)</span>'
    elif status == "Expired":
        days_ago = (today - membership.end_date).days
        time_text = f"{days_ago} days ago" if days_ago > 0 else "Today"
        return f'<span class="badge bg-danger">Expired ({time_text})</span>'
    elif status == "Expired - Transferred":
        return '<span class="badge bg-danger">Expired - Transferred</span>'
    elif status == "Upcoming":
        days_until = (membership.start_date - today).days
        return f'<span class="badge bg-primary">Upcoming ({days_until} days)</span>'
    
    return '<span class="badge bg-secondary">N/A</span>'


def get_member_primary_status(member):
    """
    Get the primary status for a member (for list views).
    Returns the most relevant status badge HTML.
    """
    status_data = get_membership_status_data(member)
    
    # Priority: Current active > Future > Expired
    if status_data['current_gp']:
        return get_status_badge_html(status_data['current_gp'][0])
    elif status_data['current_pp']:
        return get_status_badge_html(status_data['current_pp'][0])
    elif status_data['future_gp']:
        return get_status_badge_html(status_data['future_gp'][0])
    elif status_data['future_pp']:
        return get_status_badge_html(status_data['future_pp'][0])
    elif status_data['latest_expired_gp']:
        return get_status_badge_html(status_data['latest_expired_gp'])
    elif status_data['latest_expired_pp']:
        return get_status_badge_html(status_data['latest_expired_pp'])
    
    return '<span class="badge bg-secondary">N/A</span>'


def get_member_list_queryset_filters(page_type, months_param=None):
    """
    Get queryset filters for different page types.
    """
    today = timezone.now().date()
    
    if page_type == 'expired':
        # Show members who have some past membership OR transferred membership, and no current/future membership (any type)
        # This will be handled by the filter class which already includes transferred memberships
        return {
            'has_past_any': True,
            'has_current_or_future_any': False,
        }
    elif page_type == 'renewal':
        # Members whose any membership ends between today and the future date
        if months_param:
            try:
                future_date = today + relativedelta(months=int(months_param))
            except (ValueError, TypeError):
                future_date = today + timedelta(days=60)  # Default to 2 months
        else:
            future_date = today + timedelta(days=60)  # Default to 2 months
        
        # Use a more inclusive approach: check if member has any membership ending in the range
        # This will be handled by the filter class, so we return empty filters here
        # and let the DueRenewalMemberFilter handle the actual filtering
        return {}
    elif page_type == 'active':
        # Member is active if they have any current or future membership
        return {
            'has_current_or_future_any': True,
        }
    elif page_type == 'outstanding':
        # Members with outstanding balance on any payment
        return {
            'payments__rem_amount__gt': 0,
        }
    
    return {}
