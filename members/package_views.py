"""CRUD UI for configurable MembershipPackage rows."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import has_model_permission
from members.forms import MembershipPackageForm
from members.models import MembershipPackage

# Pre-migration leftovers — keep in DB for FKs but hide from GymOWl-parity catalogue UI.
_LEGACY_PACKAGE_NAMES = ('Imported Plan', 'GYM WORKOUT(4 days)')


def _can_manage_packages(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'MemberMembership', 'change')
        or has_model_permission(user, 'Member', 'add')
    )


def _catalogue_qs():
    return MembershipPackage.objects.exclude(name__in=_LEGACY_PACKAGE_NAMES)


def _category_counts() -> list[dict]:
    counts = {
        row['category']: row['n']
        for row in _catalogue_qs().values('category').annotate(n=Count('id'))
    }
    return [
        {
            'key': key,
            'label': label,
            'count': counts.get(key, 0),
        }
        for key, label in MembershipPackage.CATEGORY_CHOICES
    ]


@login_required
@require_http_methods(['GET'])
def package_list(request):
    if not _can_manage_packages(request.user):
        raise PermissionDenied('You do not have permission to manage packages.')
    from django.core.paginator import Paginator

    # Default: show active + inactive so Deactivate flips the row to Activate.
    # ?active=1 = active packages only. Legacy ?all=1 still means "show all".
    active_only = request.GET.get('active') == '1' and request.GET.get('all') != '1'
    category = (request.GET.get('category') or '').strip()
    q = (request.GET.get('q') or '').strip()

    qs = _catalogue_qs().order_by('sort_order', 'name', 'duration_value')
    if active_only:
        qs = qs.filter(is_active=True)
    if category:
        qs = qs.filter(category=category)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(program_type__icontains=q))

    page_obj = Paginator(qs, 25).get_page(request.GET.get('page'))
    return render(
        request,
        'members/package_list.html',
        {
            'packages': page_obj,
            'page_obj': page_obj,
            'active_only': active_only,
            'category': category,
            'q': q,
            'category_cards': _category_counts(),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def package_create(request):
    if not _can_manage_packages(request.user):
        raise PermissionDenied('You do not have permission to manage packages.')
    form = MembershipPackageForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        pkg = form.save()
        messages.success(request, f'Package “{pkg.name}” created.')
        return redirect('members:package_list')
    return render(
        request,
        'members/package_form.html',
        {'form': form, 'title': 'Add membership package'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def package_edit(request, pk):
    if not _can_manage_packages(request.user):
        raise PermissionDenied('You do not have permission to manage packages.')
    pkg = get_object_or_404(MembershipPackage, pk=pk)
    form = MembershipPackageForm(request.POST or None, instance=pkg)
    if request.method == 'POST' and form.is_valid():
        pkg = form.save()
        messages.success(request, f'Package “{pkg.name}” updated.')
        return redirect('members:package_list')
    return render(
        request,
        'members/package_form.html',
        {'form': form, 'title': f'Edit package: {pkg.name}', 'package': pkg},
    )


@login_required
@require_http_methods(['POST'])
def package_toggle_active(request, pk):
    if not _can_manage_packages(request.user):
        raise PermissionDenied('You do not have permission to manage packages.')
    pkg = get_object_or_404(MembershipPackage, pk=pk)
    pkg.is_active = not pkg.is_active
    pkg.save(update_fields=['is_active', 'updated_at'])
    state = 'activated' if pkg.is_active else 'deactivated'
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'is_active': pkg.is_active,
                             'msg': f'Package “{pkg.name}” {state}.'})
    messages.success(request, f'Package “{pkg.name}” {state}.')
    return redirect('members:package_list')
