from django import template
from django.utils import timezone
from datetime import date, timedelta
from dateutil.relativedelta import relativedelta

register = template.Library()

@register.filter
def get_membership_status_data(member):
    """Get membership status data for a member."""
    from members.membership_utils import get_membership_status_data
    return get_membership_status_data(member)

@register.filter
def get_status_badge_html(membership):
    """Get status badge HTML for a membership."""
    from members.membership_utils import get_status_badge_html
    return get_status_badge_html(membership)

def _as_membership_list(memberships):
    """Prefer prefetched cache: list(.all()) / iterable, not .filter()."""
    if memberships is None:
        return []
    if isinstance(memberships, (list, tuple)):
        return list(memberships)
    try:
        return list(memberships.all())
    except Exception:
        try:
            return list(memberships)
        except Exception:
            return []


@register.filter
def get_gym_gp(memberships):
    # Latest Gym/GP from prefetch-friendly list (do not .filter() — bypasses cache)
    rows = [
        m for m in _as_membership_list(memberships)
        if getattr(m, 'membership_type', None) == 'Gym' and getattr(m, 'program_type', None) == 'GP'
    ]
    if not rows:
        return None
    return sorted(rows, key=lambda m: m.end_date or m.start_date, reverse=True)[0]


@register.filter
def infer_plan_label(membership):
    """Return a human-friendly plan label based on start/end dates.
    Falls back to membership.plan when duration does not match standard plans.
    """
    try:
        if not membership or not membership.start_date or not membership.end_date:
            return getattr(membership, 'plan', 'N/A')
        days = (membership.end_date - membership.start_date).days
        # Map common durations
        if days <= 1:
            return '1 Day'
        if 28 <= days <= 31:
            return 'Monthly'
        if 89 <= days <= 92:
            return 'Quarterly'
        if 364 <= days <= 366:
            return 'Annual'
        # Approximate months when custom
        months = round(days / 30)
        if months >= 2:
            return f'{months} Months'
        return getattr(membership, 'plan', 'Custom')
    except Exception:
        return getattr(membership, 'plan', 'N/A')


@register.filter
def get_current_gym(memberships):
    """
    Return the current active Gym membership (with today between start_date and end_date),
    or fallback to the latest Gym membership by end_date.
    """
    today = timezone.now().date()
    gp = [
        m for m in _as_membership_list(memberships)
        if getattr(m, 'membership_type', None) == 'Gym' and getattr(m, 'program_type', None) == 'GP'
    ]
    current = sorted(
        [
            m for m in gp
            if m.start_date and m.end_date and m.start_date <= today <= m.end_date
        ],
        key=lambda m: m.end_date,
    )
    if current:
        return current[0]
    if not gp:
        return None
    return sorted(gp, key=lambda m: m.end_date or m.start_date, reverse=True)[0]


@register.filter
def get_pp_pp(memberships):
    """Get the latest Personal Programme membership."""
    rows = [
        m for m in _as_membership_list(memberships)
        if getattr(m, 'membership_type', None) == 'Personal Programme'
        and getattr(m, 'program_type', None) == 'PP'
    ]
    if not rows:
        return None
    return sorted(rows, key=lambda m: m.end_date or m.start_date, reverse=True)[0]

@register.filter
def get_status_from_member(member):
    """
    Get the status badge for a member's primary membership using centralized logic.
    """
    from members.membership_utils import get_member_primary_status
    return get_member_primary_status(member)

@register.filter
def duration_label(membership):
    """Return duration derived from start/end dates regardless of plan.

    - Uses exact months/days via relativedelta for clarity.
    - Falls back to plan only if dates are missing.
    """
    try:
        if not membership:
            return 'N/A'
        package = getattr(membership, 'package', None)
        if package is not None:
            label = package.get_duration_display_label()
            if label:
                return label
        start = getattr(membership, 'start_date', None)
        end = getattr(membership, 'end_date', None)
        if not start or not end:
            return getattr(membership, 'plan', 'N/A')

        # Exact delta
        delta = relativedelta(end, start)
        months = delta.years * 12 + delta.months
        days = delta.days

        if months == 0 and days <= 1:
            return '1 Day'

        parts = []
        if months:
            parts.append(f"{months} Month{'s' if months != 1 else ''}")
        if days:
            parts.append(f"{days} Day{'s' if days != 1 else ''}")
        return " ".join(parts) if parts else 'N/A'
    except Exception:
        return getattr(membership, 'plan', 'N/A')

@register.filter
def get_latest_gym_expiry_date(member):
    """Backward-compat: kept for templates that expect a GP-first expiry date.
    Returns GP expiry if available, otherwise PP. Prefer using
    get_latest_gp_expiry_date for GP-only logic.
    """
    from members.membership_utils import get_membership_status_data

    status_data = get_membership_status_data(member)

    if status_data['current_gp']:
        return status_data['current_gp'][0].end_date
    if status_data['future_gp']:
        return status_data['future_gp'][0].end_date
    if status_data['latest_expired_gp']:
        return status_data['latest_expired_gp'].end_date
    if status_data['current_pp']:
        return status_data['current_pp'][0].end_date
    if status_data['future_pp']:
        return status_data['future_pp'][0].end_date
    if status_data['latest_expired_pp']:
        return status_data['latest_expired_pp'].end_date
    return None

@register.filter
def get_latest_gp_expiry_date(member):
    """Return only the GP expiry date (active/future/last expired)."""
    from members.membership_utils import get_membership_status_data

    status_data = get_membership_status_data(member)

    if status_data['current_gp']:
        return status_data['current_gp'][0].end_date
    if status_data['future_gp']:
        return status_data['future_gp'][0].end_date
    if status_data['latest_expired_gp']:
        return status_data['latest_expired_gp'].end_date
    return None

@register.filter
def get_gp_status_from_member(member):
    """Return a status badge derived strictly from GP memberships."""
    from members.membership_utils import get_membership_status_data, get_status_badge_html

    status_data = get_membership_status_data(member)

    if status_data['current_gp']:
        return get_status_badge_html(status_data['current_gp'][0])
    if status_data['future_gp']:
        return get_status_badge_html(status_data['future_gp'][0])
    if status_data['latest_expired_gp']:
        return get_status_badge_html(status_data['latest_expired_gp'])
    return '<span class="badge bg-secondary">N/A</span>'

@register.filter
def renewal_count_badge(member):
    """Returns HTML for a renewal count badge if count is greater than 0."""
    # Check if member has renewal_count attribute, otherwise return  empty
    if hasattr(member, 'renewal_count') and member.renewal_count > 0:
        return f'<span class="badge bg-info ms-2" title="Renewal count">{member.renewal_count}</span>'
    return ''




@register.filter
def get_plan_from_member(member):
    """Get the latest plan for a member's membership (GP or PP) using centralized logic."""
    from members.membership_utils import get_membership_status_data
    
    status_data = get_membership_status_data(member)
    
    # Priority: Current GP > Future GP > Expired GP > Current PP > Future PP > Expired PP
    if status_data['current_gp']:
        return status_data['current_gp'][0].plan
    elif status_data['future_gp']:
        return status_data['future_gp'][0].plan
    elif status_data['latest_expired_gp']:
        return status_data['latest_expired_gp'].plan
    elif status_data['current_pp']:
        return status_data['current_pp'][0].plan
    elif status_data['future_pp']:
        return status_data['future_pp'][0].plan
    elif status_data['latest_expired_pp']:
        return status_data['latest_expired_pp'].plan
    
    return 'N/A'

@register.filter
def get_end_date_from_member(member):
    """Get the latest end date for a member's membership (GP or PP) from all available sources."""
    from members.membership_utils import get_membership_status_data
    
    status_data = get_membership_status_data(member)
    
    # Priority: Current GP > Future GP > Expired GP > Current PP > Future PP > Expired PP
    if status_data['current_gp']:
        return status_data['current_gp'][0].end_date.strftime('%d-%m-%Y')
    elif status_data['future_gp']:
        return status_data['future_gp'][0].end_date.strftime('%d-%m-%Y')
    elif status_data['latest_expired_gp']:
        return status_data['latest_expired_gp'].end_date.strftime('%d-%m-%Y')
    elif status_data['current_pp']:
        return status_data['current_pp'][0].end_date.strftime('%d-%m-%Y')
    elif status_data['future_pp']:
        return status_data['future_pp'][0].end_date.strftime('%d-%m-%Y')
    elif status_data['latest_expired_pp']:
        return status_data['latest_expired_pp'].end_date.strftime('%d-%m-%Y')
    
    return 'N/A'

@register.filter
def get_pp_status_from_member(member):
    """
    Get the status badge for a member's Personal Programme (PP) membership using centralized logic.
    """
    from members.membership_utils import get_membership_status_data, get_status_badge_html
    
    status_data = get_membership_status_data(member)
    
    # Priority: Current PP > Future PP > Expired PP
    if status_data['current_pp']:
        return get_status_badge_html(status_data['current_pp'][0])
    elif status_data['future_pp']:
        return get_status_badge_html(status_data['future_pp'][0])
    elif status_data['latest_expired_pp']:
        return get_status_badge_html(status_data['latest_expired_pp'])
    
    return '<span class="badge bg-secondary">N/A</span>'

@register.filter
def get_latest_pp_expiry_date(member):
    """Get the latest expiry date for a member's Personal Programme (PP) membership using centralized logic."""
    from members.membership_utils import get_membership_status_data
    
    status_data = get_membership_status_data(member)
    
    # Priority: Current PP > Future PP > Expired PP
    if status_data['current_pp']:
        return status_data['current_pp'][0].end_date
    elif status_data['future_pp']:
        return status_data['future_pp'][0].end_date
    elif status_data['latest_expired_pp']:
        return status_data['latest_expired_pp'].end_date
    
    return None

@register.filter
def to_json(value):
    """Convert a value to JSON string."""
    import json
    try:
        return json.dumps(value)
    except Exception:
        return '{}'

# Generic helper for dict lookup in templates
@register.filter(name='get_item')
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except Exception:
        return None


@register.filter
def membership_remark_display(notes):
    """Last non–add-on note line for the memberships Remark column (DB notes unchanged)."""
    from members.membership_addon import membership_remark_for_display
    return membership_remark_for_display(notes)