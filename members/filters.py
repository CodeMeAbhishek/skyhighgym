import django_filters
import re
from django import forms # Import forms
from .models import Member, MemberMembership
from django.utils import timezone
from datetime import timedelta
from dateutil.relativedelta import relativedelta
from django.db.models import Q, Max, Subquery, OuterRef, F
from django.db.models.functions import ExtractDay, ExtractMonth


def member_live_search_input_attrs(extra=None):
    """Attrs for member directory search inputs (shared live typeahead)."""
    attrs = {
        'class': 'form-control form-control-sm',
        'placeholder': 'Search by Reg No., Name, or Contact...',
        'autocomplete': 'off',
        'data-member-live-search': '1',
        'data-member-live-enter': 'submit',
        'data-member-live-dest': 'profile',
    }
    if extra:
        attrs.update(extra)
    return attrs


def filter_member_search(queryset, name, value):
    """Shared member search: exact reg_no, numeric suffix, name/phone/aadhaar/email.

    Uses iexact for registration numbers so searching ``A6`` does not also match
    ``A60``–``A69`` (icontains overmatch). Pure digits also match letter+number
    regs ending in that number (e.g. ``114`` → ``A114``).
    """
    term = (value or '').strip()
    if not term:
        return queryset

    q = (
        Q(reg_no__iexact=term) |
        Q(name__icontains=term) |
        Q(phone__icontains=term) |
        Q(aadhaar_number__icontains=term) |
        Q(email__icontains=term)
    )

    # Digits-only: also match regs whose trailing number equals the term (A114, 114).
    if re.fullmatch(r'\d+', term):
        q |= Q(reg_no__iregex=rf'^[A-Za-z]*{re.escape(term)}$')

    # Phone typed with spaces/dashes — match digits against E.164 storage (+91…).
    phone_digits = re.sub(r'\D+', '', term)
    if len(phone_digits) >= 7:
        q |= Q(phone__icontains=phone_digits)
    if len(phone_digits) == 10:
        q |= Q(phone=f'+91{phone_digits}')
    elif len(phone_digits) == 12 and phone_digits.startswith('91'):
        q |= Q(phone=f'+{phone_digits}')

    return queryset.filter(q).distinct()


def filter_birthday_today(queryset, name, value):
    """Only apply when the toggle is explicitly on (True)."""
    if value is not True:
        return queryset
    today = timezone.now().date()
    return queryset.filter(
        dob__isnull=False,
        dob__day=today.day,
        dob__month=today.month,
    )


_PLAN_SYNONYMS = {
    'annual': ['Annual', 'Yearly', 'Year'],
    'yearly': ['Annual', 'Yearly', 'Year'],
    'year': ['Annual', 'Yearly', 'Year'],
    '1 day': ['1 Day', 'One Day', '1-Day', '1day'],
    'one day': ['1 Day', 'One Day', '1-Day', '1day'],
}


def filter_by_plan(queryset, name, value):
    if not value:
        return queryset
    plans = _PLAN_SYNONYMS.get(str(value).strip().lower(), [value])
    return queryset.filter(memberships__plan__in=plans).distinct()


def filter_by_months(queryset, name, value):
    if not value:
        return queryset
    today = timezone.now().date()
    try:
        future_date = today + relativedelta(months=int(value))
    except (ValueError, TypeError):
        future_date = today + timedelta(days=60)
    return queryset.filter(
        memberships__end_date__gte=today,
        memberships__end_date__lte=future_date,
    ).distinct()

# Utility function for status filtering that can be used across filter classes
def get_members_by_status(queryset, status):
    """
    Filter members by their status, checking both the Member model fields
    and the related MemberMembership records to ensure accuracy.
    Excludes transferred memberships from active/renewal filters.
    """
    today = timezone.now().date()
    
    if status == 'renewal':
        # Members whose any membership ends within next 7 days (including today)
        # Exclude transferred memberships
        return queryset.filter(
            memberships__end_date__gte=today,
            memberships__end_date__lte=today + timedelta(days=7),
            memberships__transferred_to__isnull=True
        ).distinct()
    elif status == 'expired':
        # Members with no active membership of any type
        # Include transferred memberships as they are expired
        active_members = queryset.filter(
            memberships__start_date__lte=today,
            memberships__end_date__gte=today,
            memberships__transferred_to__isnull=True  # Exclude transferred from active
        ).distinct()
        return queryset.exclude(id__in=active_members)
    elif status == 'active':
        # Members whose any membership is valid beyond 7 days
        # Exclude transferred memberships
        return queryset.filter(
            memberships__end_date__gt=today + timedelta(days=7),
            memberships__transferred_to__isnull=True
        ).distinct()
    elif status == 'transferred':
        # Members with transferred memberships
        return queryset.filter(
            memberships__transferred_to__isnull=False
        ).distinct()
    
    return queryset


# Get actual plan values from the database for filter dropdown
def get_actual_plan_choices():
    """Build plan choices from MemberMembership.plan (cached — avoids DISTINCT every request)."""
    from django.core.cache import cache

    cache_key = 'member_filter_plan_choices'
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    membership_plans = (
        MemberMembership.objects.exclude(plan__isnull=True)
        .exclude(plan='')
        .values_list('plan', flat=True)
        .distinct()
    )

    cleaned: list[str] = []
    for p in membership_plans:
        if not p:
            continue
        plan = str(p).strip()
        if not plan or plan == 'Not provided':
            continue
        if plan.lower() in {'yearly', 'year'}:
            plan = 'Annual'
        if plan.lower() in {'one day', '1-day', '1day'}:
            plan = '1 Day'
        cleaned.append(plan)

    unique_plans = sorted(set(cleaned))
    choices = [('', '---------')] + [(p, p) for p in unique_plans]
    # 10 minutes — plan list changes rarely; first hit still pays one DISTINCT
    cache.set(cache_key, choices, 600)
    return choices

def get_reg_no_series_choices():
    """Static REG NO series choices (no full-table scan on every filter render).

    Filtering still uses ``filter_by_reg_no_series`` against live data.
    """
    return [
        ('', 'All Series'),
        ('NUM', 'Numeric Series (e.g., 1, 2, 3...)'),
        ('A', 'A Series (e.g., A1, A2, A3...)'),
        ('B', 'B Series (e.g., B1, B2, B3...)'),
        ('C', 'C Series (e.g., C1, C2, C3...)'),
        ('D', 'D Series (e.g., D1, D2, D3...)'),
        ('E', 'E Series (e.g., E1, E2, E3...)'),
        ('UQ', 'UQ Series (e.g., UQ-1, UQ-2, UQ-3...)'),
        ('OTHER', 'Other Series (all remaining formats)'),
    ]

PROGRAM_TYPE_CHOICES = [
    ('', 'All Program Types'),
    ('GP', 'General Programme (GP)'),
    ('PP', 'Personal Programme (PP)'),
]

GENDER_FILTER_CHOICES = [
    ('', 'All Genders'),
    ('male', 'Male'),
    ('female', 'Female'),
    ('other', 'Other'),
    ('prefer_not', 'Prefer not to say'),
]


def _gender_filter():
    return django_filters.ChoiceFilter(
        field_name='gender',
        choices=GENDER_FILTER_CHOICES,
        label='Gender',
        empty_label=None,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'}),
    )


def filter_by_reg_no_series(queryset, name, value):
    if not value:
        return queryset
    if value == 'NUM':
        return queryset.filter(reg_no__regex=r'^\d+$')
    if value == 'UQ':
        return queryset.filter(reg_no__istartswith='UQ')
    if value == 'OTHER':
        # Exclude known patterns: pure numeric, UQ*, A-E + digits
        return queryset.exclude(reg_no__regex=r'^\d+$')\
            .exclude(reg_no__istartswith='UQ')\
            .exclude(reg_no__regex=r'^[A-Ea-e]\d+$')
    # Letter-prefixed series
    return queryset.filter(reg_no__iregex=rf'^{re.escape(value)}\d+$')

class MemberFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method=filter_member_search,
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs=member_live_search_input_attrs()),
    )
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method=filter_by_plan,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    status = django_filters.CharFilter(method='filter_by_status')
    reg_no = django_filters.CharFilter(
        lookup_expr='iexact',
        label='Registration Number',
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm'})
    )
    gender = _gender_filter()
    months = django_filters.NumberFilter(method=filter_by_months, label='Renewal in (upcoming months)')
    reg_no_series = django_filters.ChoiceFilter(
        choices=get_reg_no_series_choices,
        label='Registration Number Series',
        method=filter_by_reg_no_series,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    program_type = django_filters.ChoiceFilter(
        choices=PROGRAM_TYPE_CHOICES,
        label='Program Type',
        method='filter_by_program_type',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    birthday_today = django_filters.BooleanFilter(
        method=filter_birthday_today,
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )

    def filter_by_status(self, queryset, name, value):
        return get_members_by_status(queryset, value)

    def filter_by_program_type(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(memberships__program_type=value).distinct()

    class Meta:
        model = Member
        fields = ['reg_no']

class ActiveMemberFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method=filter_member_search,
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs=member_live_search_input_attrs()),
    )
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method=filter_by_plan,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    reg_no_series = django_filters.ChoiceFilter(
        choices=get_reg_no_series_choices,
        label='Registration Number Series',
        method=filter_by_reg_no_series,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    gender = _gender_filter()
    birthday_today = django_filters.BooleanFilter(
        method=filter_birthday_today,
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )

    class Meta:
        model = Member
        fields = []

class DueRenewalMemberFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method=filter_member_search,
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs=member_live_search_input_attrs()),
    )
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method=filter_by_plan,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    reg_no = django_filters.CharFilter(
        lookup_expr='iexact',
        label='Registration Number',
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm'})
    )
    months = django_filters.NumberFilter(
        method=filter_by_months,
        label='Renewal in (upcoming months)',
        initial=2
    )
    reg_no_series = django_filters.ChoiceFilter(
        choices=get_reg_no_series_choices,
        label='Registration Number Series',
        method=filter_by_reg_no_series,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    gender = _gender_filter()
    birthday_today = django_filters.BooleanFilter(
        method=filter_birthday_today,
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    without_resale = django_filters.BooleanFilter(
        method='filter_without_resale',
        label='Without Resale Payment',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def filter_without_resale(self, queryset, name, value):
        """Exclude members who already have a RESALE payment on file."""
        if value:
            return queryset.exclude(payments__payment_type='RESALE').distinct()
        return queryset

    class Meta:
        model = Member
        fields = ['reg_no']

class ExpiredMemberFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method=filter_member_search,
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs=member_live_search_input_attrs()),
    )
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method=filter_by_plan,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    status = django_filters.CharFilter(method='filter_by_status')
    reg_no_series = django_filters.ChoiceFilter(
        choices=get_reg_no_series_choices,
        label='Registration Number Series',
        method=filter_by_reg_no_series,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    gender = _gender_filter()
    birthday_today = django_filters.BooleanFilter(
        method=filter_birthday_today,
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )

    def filter_by_status(self, queryset, name, value):
        return get_members_by_status(queryset, value)

    class Meta:
        model = Member
        fields = []
