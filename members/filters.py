import django_filters
import re
from django import forms # Import forms
from .models import Member, MemberMembership
from django.utils import timezone
from datetime import timedelta
from django.db.models import Q, Max, Subquery, OuterRef, F
from django.db.models.functions import ExtractDay, ExtractMonth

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
    """Build plan choices from both MemberMembership.plan and Member.membership_plan.
    Also normalize common synonyms (e.g., 'Yearly' -> 'Annual')."""
    # Pull distinct plans from membership periods
    membership_plans = MemberMembership.objects.exclude(plan__isnull=True).values_list('plan', flat=True).distinct()

    # Clean
    raw_plans = list(membership_plans)
    cleaned: list[str] = []
    for p in raw_plans:
        if not p:
            continue
        plan = str(p).strip()
        if not plan or plan == 'Not provided':
            continue
        # Normalize synonyms
        if plan.lower() in {'yearly', 'year'}:
            plan = 'Annual'
        if plan.lower() in {'one day', '1-day', '1day'}:
            plan = '1 Day'
        cleaned.append(plan)

    # De-duplicate and sort
    unique_plans = sorted(set(cleaned))

    # Build choices
    choices = [('', '---------')] + [(p, p) for p in unique_plans]
    return choices

def get_reg_no_series_choices():
    """Dynamically build REG NO series choices from existing data.
    - Numeric-only REG NOs -> value 'NUM'
    - Prefix 'UQ' (e.g., UQ-1, UQ123) -> value 'UQ'
    - Letter prefix + digits (e.g., A123, B45, C1, D2, E3) -> value is that prefix (upper)
    - OTHER covers any reg_no that doesn't fit the known series above
    Always includes all available series: NUM, A, B, C, D, E, UQ
    """
    # Always include all standard series
    standard_series = {
        'NUM': 'Numeric Series (e.g., 1, 2, 3...)',
        'A': 'A Series (e.g., A1, A2, A3...)',
        'B': 'B Series (e.g., B1, B2, B3...)',
        'C': 'C Series (e.g., C1, C2, C3...)',
        'D': 'D Series (e.g., D1, D2, D3...)',
        'E': 'E Series (e.g., E1, E2, E3...)',
        'UQ': 'UQ Series (e.g., UQ-1, UQ-2, UQ-3...)',
        'OTHER': 'Other Series (all remaining formats)',
    }
    
    # Check which series actually have members
    prefixes: set[str] = set()
    has_numeric = False
    has_uq = False

    for reg_no in Member.objects.exclude(reg_no__isnull=True).values_list('reg_no', flat=True).iterator():
        if not reg_no:
            continue
        s = str(reg_no).strip()
        if not s:
            continue
        if re.fullmatch(r"\d+", s):
            has_numeric = True
            continue
        if s.upper().startswith('UQ'):
            has_uq = True
            continue
        m = re.match(r"^([A-Za-z]+)(\d+)$", s)
        if m:
            prefixes.add(m.group(1).upper())

    choices = [('', 'All Series')]
    
    # Add standard series that have members or are always available
    if has_numeric or 'NUM' in standard_series:
        choices.append(('NUM', standard_series['NUM']))
    if 'A' in prefixes or 'A' in standard_series:
        choices.append(('A', standard_series['A']))
    if 'B' in prefixes or 'B' in standard_series:
        choices.append(('B', standard_series['B']))
    if 'C' in prefixes or 'C' in standard_series:
        choices.append(('C', standard_series['C']))
    if 'D' in prefixes or 'D' in standard_series:
        choices.append(('D', standard_series['D']))
    if 'E' in prefixes or 'E' in standard_series:
        choices.append(('E', standard_series['E']))
    if has_uq or 'UQ' in standard_series:
        choices.append(('UQ', standard_series['UQ']))
    # Always expose OTHER
    choices.append(('OTHER', standard_series['OTHER']))
    
    # Add any other non-standard prefixes found in the database
    for p in sorted(prefixes):
        if p not in ['A', 'B', 'C', 'D', 'E', 'UQ']:
            example = f"{p}123"
            choices.append((p, f"{p} Series (e.g., {example})"))
    
    return choices

PROGRAM_TYPE_CHOICES = [
    ('', 'All Program Types'),
    ('GP', 'General Programme (GP)'),
    ('PP', 'Personal Programme (PP)'),
]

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
        method='filter_search',
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-sm',
            'placeholder': 'Search by Reg No., Name, or Contact...'
        })
    )
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method='filter_by_plan',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    status = django_filters.CharFilter(method='filter_by_status')
    reg_no = django_filters.CharFilter(
        lookup_expr='icontains',
        label='Registration Number contains',
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm'})
    )
    
    def filter_search(self, queryset, name, value):
        """Unified search across reg_no, name, and phone"""
        if not value:
            return queryset
        return queryset.filter(
            Q(reg_no__icontains=value) |
            Q(name__icontains=value) |
            Q(phone__icontains=value)
        ).distinct()
    months = django_filters.NumberFilter(method='filter_by_months', label='Renewal in (upcoming months)')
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
        method='filter_birthday_today',
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    
    def filter_by_plan(self, queryset, name, value):
        """Filter members by plan in either Member model or MemberMembership model"""
        if not value:
            return queryset
            
        # Filter by membership_plan in Member model OR plan in MemberMembership model
        return queryset.filter(
            Q(memberships__plan=value)
        ).distinct()
            
    def filter_by_status(self, queryset, name, value):
        return get_members_by_status(queryset, value)

    def filter_by_months(self, queryset, name, value):
        if value:
            today = timezone.now().date()
            future_date = today + timedelta(days=30*int(value))
            return queryset.filter(
                # Consider any membership type (GP or PP) for renewals
                memberships__end_date__gte=today,
                memberships__end_date__lte=future_date
            ).distinct()
        return queryset

    def filter_by_program_type(self, queryset, name, value):
        if not value:
            return queryset
        # Filter by program_type in Member model OR MemberMembership model
        return queryset.filter(
            Q(memberships__program_type=value)
        ).distinct()
    
    def filter_birthday_today(self, queryset, name, value):
        """Filter members whose birthday is today"""
        if not value:
            return queryset
        
        today = timezone.now().date()
        return queryset.filter(
            dob__isnull=False,
            dob__day=today.day,
            dob__month=today.month
        )

    class Meta:
        model = Member
        fields = {
            'reg_no': ['icontains']
        }
        # Note: Filtering by the 'membership_status' property directly is complex.
        # We might need a custom filter method or pre-annotate the queryset
        # if filtering by status (Active/Expiring/Expired) is strictly required here. 

class ActiveMemberFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-sm',
            'placeholder': 'Search by Reg No., Name, or Contact...'
        })
    )
    
    def filter_search(self, queryset, name, value):
        """Unified search across reg_no, name, and phone"""
        if not value:
            return queryset
        return queryset.filter(
            Q(reg_no__icontains=value) |
            Q(name__icontains=value) |
            Q(phone__icontains=value)
        ).distinct()
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method='filter_by_plan',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    reg_no_series = django_filters.ChoiceFilter(
        choices=get_reg_no_series_choices,
        label='Registration Number Series',
        method=filter_by_reg_no_series,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    birthday_today = django_filters.BooleanFilter(
        method='filter_birthday_today',
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    # Removed the additional expiry_months filter as requested

    def filter_by_plan(self, queryset, name, value):
        """Filter members by plan in either Member model or MemberMembership model"""
        if not value:
            return queryset
            
        # Filter by membership_plan in Member model OR plan in MemberMembership model
        return queryset.filter(
            Q(memberships__plan=value)
        ).distinct()

    def filter_birthday_today(self, queryset, name, value):
        if not value:
            return queryset
        today = timezone.now().date()
        return queryset.filter(
            dob__isnull=False,
            dob__day=today.day,
            dob__month=today.month
        )

    class Meta:
        model = Member
        fields = {}

class DueRenewalMemberFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-sm',
            'placeholder': 'Search by Reg No., Name, or Contact...'
        })
    )
    
    def filter_search(self, queryset, name, value):
        """Unified search across reg_no, name, and phone"""
        if not value:
            return queryset
        return queryset.filter(
            Q(reg_no__icontains=value) |
            Q(name__icontains=value) |
            Q(phone__icontains=value)
        ).distinct()
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method='filter_by_plan',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    reg_no = django_filters.CharFilter(
        lookup_expr='icontains',
        label='Registration Number contains',
        widget=forms.TextInput(attrs={'class': 'form-control form-control-sm'})
    )
    months = django_filters.NumberFilter(
        method='filter_by_months',
        label='Renewal in (upcoming months)',
        initial=2
    )
    reg_no_series = django_filters.ChoiceFilter(
        choices=get_reg_no_series_choices,
        label='Registration Number Series',
        method=filter_by_reg_no_series,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    birthday_today = django_filters.BooleanFilter(
        method='filter_birthday_today',
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    
    def filter_by_plan(self, queryset, name, value):
        """Filter members by plan in either Member model or MemberMembership model"""
        if not value:
            return queryset
            
        # Filter by membership_plan in Member model OR plan in MemberMembership model
        return queryset.filter(
            Q(memberships__plan=value)
        ).distinct()
        
    def filter_by_months(self, queryset, name, value):
        if value:
            today = timezone.now().date()
            future_date = today + timedelta(days=30*int(value))
            return queryset.filter(
                # Consider any membership type (GP or PP) for renewals
                memberships__end_date__gte=today,
                memberships__end_date__lte=future_date
            ).distinct()
        return queryset

    def filter_birthday_today(self, queryset, name, value):
        if not value:
            return queryset
        today = timezone.now().date()
        return queryset.filter(
            dob__isnull=False,
            dob__day=today.day,
            dob__month=today.month
        )
    
    class Meta:
        model = Member
        fields = {
            'reg_no': ['icontains']
        }

class ExpiredMemberFilter(django_filters.FilterSet):
    search = django_filters.CharFilter(
        method='filter_search',
        label='Search by Reg No., Name, or Contact',
        widget=forms.TextInput(attrs={
            'class': 'form-control form-control-sm',
            'placeholder': 'Search by Reg No., Name, or Contact...'
        })
    )
    
    def filter_search(self, queryset, name, value):
        """Unified search across reg_no, name, and phone"""
        if not value:
            return queryset
        return queryset.filter(
            Q(reg_no__icontains=value) |
            Q(name__icontains=value) |
            Q(phone__icontains=value)
        ).distinct()
    membership_plan = django_filters.ChoiceFilter(
        choices=get_actual_plan_choices,
        label='Membership Plan',
        method='filter_by_plan',
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    status = django_filters.CharFilter(method='filter_by_status')
    reg_no_series = django_filters.ChoiceFilter(
        choices=get_reg_no_series_choices,
        label='Registration Number Series',
        method=filter_by_reg_no_series,
        widget=forms.Select(attrs={'class': 'form-select form-select-sm'})
    )
    birthday_today = django_filters.BooleanFilter(
        method='filter_birthday_today',
        label='Birthday Today',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'})
    )
    # Removed the additional expired_months filter as requested

    def filter_by_plan(self, queryset, name, value):
        """Filter members by plan in either Member model or MemberMembership model"""
        if not value:
            return queryset
            
        # Filter by membership_plan in Member model OR plan in MemberMembership model
        return queryset.filter(
            Q(memberships__plan=value)
        ).distinct()

    def filter_by_status(self, queryset, name, value):
        return get_members_by_status(queryset, value)

    def filter_birthday_today(self, queryset, name, value):
        if not value:
            return queryset
        today = timezone.now().date()
        return queryset.filter(
            dob__isnull=False,
            dob__day=today.day,
            dob__month=today.month
        )

    class Meta:
        model = Member
        fields = {}
