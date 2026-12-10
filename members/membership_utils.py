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

    Uses the prefetched ``memberships`` cache when available. Calling
    ``memberships.filter(...)`` would bypass prefetch and fire many remote
    Postgres round-trips (very slow on Render Free + Supabase).
    """
    cache_attr = '_vfg_membership_status_cache'
    cached = getattr(member, cache_attr, None)
    if cached is not None:
        return cached

    today = timezone.now().date()
    # ``.all()`` hits the prefetch cache; ``.filter()`` would not.
    all_ms = list(member.memberships.all())

    def _is_gp(m):
        return m.membership_type == 'Gym' and m.program_type == 'GP'

    def _is_pp(m):
        return m.membership_type == 'Personal Programme' and m.program_type == 'PP'

    def _not_transferred(m):
        return getattr(m, 'transferred_to_id', None) is None

    def _is_current(m):
        return (
            m.start_date
            and m.end_date
            and m.start_date <= today <= m.end_date
            and _not_transferred(m)
        )

    def _is_future(m):
        return m.start_date and m.start_date > today and _not_transferred(m)

    def _is_expired(m):
        return (m.end_date and m.end_date < today) or not _not_transferred(m)

    gp_all = [m for m in all_ms if _is_gp(m)]
    pp_all = [m for m in all_ms if _is_pp(m)]

    current_gp = sorted([m for m in gp_all if _is_current(m)], key=lambda m: m.end_date or today)
    current_pp = sorted([m for m in pp_all if _is_current(m)], key=lambda m: m.end_date or today)
    future_gp = sorted([m for m in gp_all if _is_future(m)], key=lambda m: m.start_date or today)
    future_pp = sorted([m for m in pp_all if _is_future(m)], key=lambda m: m.start_date or today)
    expired_gp = sorted(
        [m for m in gp_all if _is_expired(m)],
        key=lambda m: m.end_date or today,
        reverse=True,
    )
    expired_pp = sorted(
        [m for m in pp_all if _is_expired(m)],
        key=lambda m: m.end_date or today,
        reverse=True,
    )

    def _latest(rows):
        return sorted(
            rows,
            key=lambda m: (m.end_date or today, m.start_date or today),
            reverse=True,
        )[0] if rows else None

    latest_gp = _latest(gp_all)
    latest_pp = _latest(pp_all)
    latest_any = _latest(all_ms)

    active_gp_list = list(current_gp) + list(future_gp)
    active_pp_list = list(current_pp) + list(future_pp)
    current_gp_ids = {m.pk for m in current_gp}
    current_pp_ids = {m.pk for m in current_pp}

    for m in active_gp_list:
        m.is_current = m.pk in current_gp_ids
    for m in active_pp_list:
        m.is_current = m.pk in current_pp_ids

    result = {
        'current_gp': current_gp,
        'current_pp': current_pp,
        'future_gp': future_gp,
        'future_pp': future_pp,
        'active_gp': active_gp_list,
        'active_pp': active_pp_list,
        'expired_gp': expired_gp,
        'expired_pp': expired_pp,
        'latest_gp': latest_gp,
        'latest_pp': latest_pp,
        'latest_any': latest_any,
        'has_active_any': bool(active_gp_list or active_pp_list),
        'has_current_any': bool(current_gp or current_pp),
        'has_future_any': bool(future_gp or future_pp),
        'has_expired_any': bool(expired_gp or expired_pp),
        'latest_expired_gp': expired_gp[0] if expired_gp else None,
        'latest_expired_pp': expired_pp[0] if expired_pp else None,
    }
    setattr(member, cache_attr, result)
    return result


# Power BI-style sort options for member list (value → label)
MEMBER_SORT_OPTIONS = [
    ('-pk', 'Newest first'),
    ('pk', 'Oldest first'),
    ('name', 'Name (A–Z)'),
    ('-name', 'Name (Z–A)'),
    ('reg_no', 'Reg No (A–Z)'),
    ('-reg_no', 'Reg No (Z–A)'),
    ('nearest_expiring_date', 'Membership expiry (soonest)'),
    ('-nearest_expiring_date', 'Membership expiry (latest)'),
    ('-latest_past_end_any', 'Recently expired first'),
    ('latest_past_end_any', 'Expired longest ago'),
    ('latest_plan', 'Plan (A–Z)'),
    ('-latest_plan', 'Plan (Z–A)'),
    ('gender', 'Gender (A–Z)'),
    ('-gender', 'Gender (Z–A)'),
]

MEMBER_SORT_OUTSTANDING_OPTIONS = [
    ('-total_outstanding', 'Outstanding (high → low)'),
    ('total_outstanding', 'Outstanding (low → high)'),
]

_MEMBER_SORT_ALIASES = {
    # Legacy query values from older column links
    'membership_end_date': 'nearest_expiring_date',
    '-membership_end_date': '-nearest_expiring_date',
    'membership_plan': 'latest_plan',
    '-membership_plan': '-latest_plan',
}


def default_member_list_sort(page_type):
    """Default sort when the user has not chosen one."""
    if page_type in ('active', 'renewal'):
        return 'nearest_expiring_date'
    if page_type == 'expired':
        return '-latest_past_end_any'
    if page_type == 'outstanding':
        return '-total_outstanding'
    # Main members list: recently added on top
    return '-pk'


def member_sort_choices(page_type=None):
    """Choices for the Sort by dropdown (includes outstanding-only options when needed)."""
    choices = list(MEMBER_SORT_OPTIONS)
    if page_type == 'outstanding':
        choices = list(MEMBER_SORT_OUTSTANDING_OPTIONS) + choices
    return choices


def normalize_member_sort(sort_by, page_type=None):
    """Map request sort value to a safe order_by key; fall back to page default."""
    allowed = {value for value, _label in member_sort_choices(page_type)}
    raw = (sort_by or '').strip()
    raw = _MEMBER_SORT_ALIASES.get(raw, raw)
    if raw in allowed:
        return raw
    return default_member_list_sort(page_type)


def apply_member_list_sort(queryset, sort_by, page_type=None):
    """Apply validated sort; always add pk as a stable tie-breaker."""
    key = normalize_member_sort(sort_by, page_type)
    if key in ('pk', '-pk'):
        return queryset.order_by(key)
    # Nulls last-ish: secondary pk keeps pagination stable
    if key.startswith('-'):
        return queryset.order_by(key, '-pk')
    return queryset.order_by(key, 'pk')


# Sorts that require get_member_list_annotations() subqueries.
_ANNOTATED_SORT_KEYS = frozenset({
    'nearest_expiring_date',
    '-nearest_expiring_date',
    'latest_past_end_any',
    '-latest_past_end_any',
    'latest_plan',
    '-latest_plan',
})


def member_list_needs_annotations(page_type=None, sort_by=None):
    """
    True when active/expired filters or annotated sorts need membership subqueries.

    Default main list (sort=-pk / name / reg_no / gender) skips annotations so
    COUNT + page SELECT stay cheap over high-latency Postgres (Render SG → Mumbai).
    """
    if page_type in ('active', 'expired'):
        return True
    key = normalize_member_sort(sort_by, page_type)
    return key in _ANNOTATED_SORT_KEYS


def get_member_list_annotations():
    """
    Get queryset annotations for member list views.
    Returns annotations that can be applied to Member querysets.
    """
    from .models import MemberMembership
    today = timezone.now().date()
    
    # Any-type membership logic (independent of GP/PP and Gym/PP types)
    # Exclude transferred memberships from current/future
    any_current_or_future_qs = MemberMembership.all_objects.filter(
        member=OuterRef('pk'),
        end_date__gte=today,
        transferred_to__isnull=True
    )
    
    any_past_qs = MemberMembership.all_objects.filter(
        member=OuterRef('pk'),
    ).filter(
        Q(end_date__lt=today) | Q(transferred_to__isnull=False)
    )
    
    latest_past_end_any = MemberMembership.all_objects.filter(
        member=OuterRef('pk'),
    ).filter(
        Q(end_date__lt=today) | Q(transferred_to__isnull=False)
    ).order_by('-end_date').values('end_date')[:1]
    
    
    # Nearest expiring date: get the earliest end_date that is >= today
    nearest_expiring_date = MemberMembership.all_objects.filter(
        member=OuterRef('pk'),
        end_date__gte=today
    ).order_by('end_date').values('end_date')[:1]

    # Most recent membership plan (by end_date) for Plan A–Z / Z–A sorting
    latest_plan = MemberMembership.all_objects.filter(
        member=OuterRef('pk'),
    ).order_by('-end_date').values('plan')[:1]
    
    return {
        'has_current_or_future_any': Exists(any_current_or_future_qs),
        'has_past_any': Exists(any_past_qs),
        'latest_past_end_any': Subquery(latest_past_end_any),
        'nearest_expiring_date': Subquery(nearest_expiring_date),
        'latest_plan': Subquery(latest_plan),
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
