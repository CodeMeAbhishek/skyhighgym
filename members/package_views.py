"""CRUD UI for configurable MembershipPackage rows."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import has_model_permission
from members.forms import MembershipPackageForm
from members.models import MembershipPackage


def _can_manage_packages(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'MemberMembership', 'change')
        or has_model_permission(user, 'Member', 'add')
    )


@login_required
@require_http_methods(['GET'])
def package_list(request):
    if not _can_manage_packages(request.user):
        raise PermissionDenied('You do not have permission to manage packages.')
    show_inactive = request.GET.get('all') == '1'
    qs = MembershipPackage.objects.all()
    if not show_inactive:
        qs = qs.filter(is_active=True)
    return render(
        request,
        'members/package_list.html',
        {
            'packages': qs,
            'show_inactive': show_inactive,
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
    messages.success(request, f'Package “{pkg.name}” {state}.')
    return redirect('members:package_list')
