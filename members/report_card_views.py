"""Member Report Card CRUD (GymOWl /report/member-report-card parity)."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import has_model_permission
from members.forms import MemberReportCardForm
from members.models import Member, MemberBodyProfile, MemberReportCard
from members.utils.report_queries import default_sales_range, parse_report_date


def _can_view(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'MemberReportCard', 'view')
    )


def _can_add(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'MemberReportCard', 'add')


def _can_change(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'MemberReportCard', 'change')


def _can_delete(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'MemberReportCard', 'delete')


def _sync_body_profile(card: MemberReportCard) -> None:
    profile = MemberBodyProfile.objects.filter(member_id=card.member_id).first()
    if not profile:
        return
    profile.age = card.age
    profile.height_cm = card.height_cm
    profile.weight_kg = card.weight_kg
    profile.save(update_fields=['age', 'height_cm', 'weight_kg', 'updated_at'])


def _delta_rows(card: MemberReportCard, previous: MemberReportCard | None) -> list[dict]:
    if not previous:
        return []
    fields = [
        ('weight_kg', 'Weight (kg)'),
        ('bmi', 'BMI'),
        ('body_fat_percent', 'Body fat %'),
        ('skeletal_muscles', 'Skeletal muscles'),
        ('visceral_fat', 'Visceral fat'),
        ('chest_cm', 'Chest (cm)'),
        ('waist_cm', 'Waist (cm)'),
        ('hips_cm', 'Glutes (cm)'),
        ('shoulder_cm', 'Shoulder (cm)'),
    ]
    rows = []
    for attr, label in fields:
        cur = getattr(card, attr)
        prev = getattr(previous, attr)
        if cur is None or prev is None:
            continue
        rows.append({
            'label': label,
            'current': cur,
            'previous': prev,
            'delta': cur - prev,
        })
    return rows


@login_required
@require_http_methods(['GET'])
def report_card_list(request):
    if not _can_view(request.user):
        raise PermissionDenied('You do not have permission to view report cards.')

    default_from, default_to = default_sales_range()
    # Wider default for assessments: last 365 days ending today
    from datetime import timedelta
    from django.utils import timezone

    today = timezone.now().date()
    default_from = today - timedelta(days=365)
    date_from = parse_report_date(request.GET.get('from'), default_from)
    date_to = parse_report_date(request.GET.get('to'), today)
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    search = (request.GET.get('q') or '').strip()

    qs = (
        MemberReportCard.objects.select_related('member', 'created_by')
        .exclude(member__is_hidden=True)
        .filter(recorded_on__gte=date_from, recorded_on__lte=date_to)
        .order_by('-recorded_on', '-pk')
    )
    if search:
        qs = qs.filter(
            Q(member__name__icontains=search)
            | Q(member__reg_no__icontains=search)
            | Q(member__phone__icontains=search)
        )

    counts = {
        row['member_id']: row['c']
        for row in MemberReportCard.objects.values('member_id').annotate(c=Count('id'))
    }

    from members.utils.report_pagination import paginate_report

    page_obj, page_ctx = paginate_report(request, qs)
    for card in page_obj:
        card.display_number = counts.get(card.member_id, 0)

    return render(
        request,
        'members/report_cards/list.html',
        {
            **page_ctx,
            'date_from': date_from,
            'date_to': date_to,
            'search': search,
            'can_add': _can_add(request.user),
            'can_change': _can_change(request.user),
            'can_delete': _can_delete(request.user),
            'total_count': page_obj.paginator.count,
            'member_scoped': False,
            'member': None,
            'has_date_filter': bool(request.GET.get('from') or request.GET.get('to')),
        },
    )


@login_required
@require_http_methods(['GET'])
def member_report_card_list(request, pk):
    if not _can_view(request.user):
        raise PermissionDenied('You do not have permission to view report cards.')

    member = get_object_or_404(Member.objects, pk=pk)
    qs = (
        MemberReportCard.objects.filter(member=member)
        .select_related('created_by')
        .order_by('-recorded_on', '-pk')
    )
    total = qs.count()
    from members.utils.report_pagination import paginate_report

    page_obj, page_ctx = paginate_report(request, qs)
    for card in page_obj:
        card.display_number = total

    return render(
        request,
        'members/report_cards/list.html',
        {
            **page_ctx,
            'date_from': None,
            'date_to': None,
            'search': '',
            'can_add': _can_add(request.user),
            'can_change': _can_change(request.user),
            'can_delete': _can_delete(request.user),
            'total_count': page_obj.paginator.count,
            'member_scoped': True,
            'member': member,
            'has_date_filter': False,
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def report_card_add(request, pk=None):
    if not _can_add(request.user):
        raise PermissionDenied('You do not have permission to add report cards.')

    member_fixed = get_object_or_404(Member.objects, pk=pk) if pk else None
    form = MemberReportCardForm(
        request.POST or None,
        member_fixed=member_fixed,
    )
    if request.method == 'POST' and form.is_valid():
        card = form.save(commit=False)
        card.created_by = request.user
        if not card.bmi:
            card.bmi = MemberReportCard.compute_bmi(card.height_cm, card.weight_kg)
        card.save()
        _sync_body_profile(card)
        messages.success(request, f'Report card saved for {card.member.name}.')
        return redirect('members:report_card_detail', card_pk=card.pk)

    return render(
        request,
        'members/report_cards/form.html',
        {
            'form': form,
            'is_edit': False,
            'member': member_fixed,
            'card': None,
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def report_card_edit(request, card_pk):
    if not _can_change(request.user):
        raise PermissionDenied('You do not have permission to edit report cards.')

    card = get_object_or_404(MemberReportCard.objects.select_related('member').exclude(member__is_hidden=True), pk=card_pk)
    form = MemberReportCardForm(
        request.POST or None,
        instance=card,
        member_fixed=card.member,
    )
    if request.method == 'POST' and form.is_valid():
        card = form.save(commit=False)
        if not card.bmi:
            card.bmi = MemberReportCard.compute_bmi(card.height_cm, card.weight_kg)
        card.save()
        _sync_body_profile(card)
        messages.success(request, f'Report card updated for {card.member.name}.')
        return redirect('members:report_card_detail', card_pk=card.pk)

    return render(
        request,
        'members/report_cards/form.html',
        {
            'form': form,
            'is_edit': True,
            'member': card.member,
            'card': card,
        },
    )


@login_required
@require_http_methods(['GET'])
def report_card_detail(request, card_pk):
    if not _can_view(request.user):
        raise PermissionDenied('You do not have permission to view report cards.')

    card = get_object_or_404(MemberReportCard.objects.select_related('member', 'created_by').exclude(member__is_hidden=True), pk=card_pk)
    previous = card.previous_card()
    return render(
        request,
        'members/report_cards/detail.html',
        {
            'card': card,
            'previous': previous,
            'deltas': _delta_rows(card, previous),
            'card_number': card.member_card_number(),
            'can_change': _can_change(request.user),
            'can_delete': _can_delete(request.user),
            'can_add': _can_add(request.user),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def report_card_delete(request, card_pk):
    if not _can_delete(request.user):
        raise PermissionDenied('You do not have permission to delete report cards.')

    card = get_object_or_404(MemberReportCard.objects.select_related('member').exclude(member__is_hidden=True), pk=card_pk)
    member_id = card.member_id
    if request.method == 'POST':
        member_name = card.member.name
        recorded = card.recorded_on.strftime('%d-%m-%Y')
        card.delete()
        messages.success(request, f'Report card for {member_name} on {recorded} was deleted.')
        return redirect('members:member_report_card_list', pk=member_id)

    return render(
        request,
        'members/report_cards/confirm_delete.html',
        {'card': card},
    )
