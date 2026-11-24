"""Group class schedule and booking views."""

from __future__ import annotations

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import has_model_permission

from .forms import ClassBookingForm, GroupClassForm
from .models import ClassBooking, GroupClass


def _can_view(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Member', 'view')
        or has_model_permission(user, 'Employee', 'view')
    )


def _can_manage(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Member', 'add')
        or has_model_permission(user, 'Member', 'change')
        or has_model_permission(user, 'Employee', 'change')
    )


@login_required
def class_list(request):
    if not _can_view(request.user):
        raise PermissionDenied
    today = date.today()
    show = request.GET.get('show', 'upcoming')
    qs = GroupClass.objects.select_related('instructor').annotate(
        active_bookings=Count('bookings', filter=Q(bookings__status=ClassBooking.STATUS_BOOKED)),
    )
    if show == 'past':
        qs = qs.filter(session_date__lt=today).order_by('-session_date', '-start_time')
    elif show == 'all':
        qs = qs.order_by('-session_date', 'start_time')
    else:
        qs = qs.filter(session_date__gte=today, is_active=True).order_by('session_date', 'start_time')

    q = (request.GET.get('q') or '').strip()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(instructor__name__icontains=q))

    page = Paginator(qs, 20).get_page(request.GET.get('page'))
    return render(
        request,
        'classes/class_list.html',
        {
            'page_obj': page,
            'classes': page,
            'show': show,
            'q': q,
            'can_manage': _can_manage(request.user),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def class_add(request):
    if not _can_manage(request.user):
        raise PermissionDenied
    if request.method == 'POST':
        form = GroupClassForm(request.POST)
        if form.is_valid():
            obj = form.save()
            messages.success(request, f'Class “{obj.name}” scheduled.')
            return redirect('classes:class_detail', pk=obj.pk)
    else:
        form = GroupClassForm(initial={
            'session_date': date.today() + timedelta(days=1),
            'capacity': 20,
            'is_active': True,
        })
    return render(request, 'classes/class_form.html', {'form': form, 'title': 'Add group class'})


@login_required
@require_http_methods(['GET', 'POST'])
def class_edit(request, pk):
    if not _can_manage(request.user):
        raise PermissionDenied
    obj = get_object_or_404(GroupClass, pk=pk)
    if request.method == 'POST':
        form = GroupClassForm(request.POST, instance=obj)
        if form.is_valid():
            form.save()
            messages.success(request, 'Class updated.')
            return redirect('classes:class_detail', pk=obj.pk)
    else:
        form = GroupClassForm(instance=obj)
    return render(request, 'classes/class_form.html', {'form': form, 'title': 'Edit group class', 'object': obj})


@login_required
@require_http_methods(['GET', 'POST'])
def class_detail(request, pk):
    if not _can_view(request.user):
        raise PermissionDenied
    obj = get_object_or_404(
        GroupClass.objects.select_related('instructor'),
        pk=pk,
    )
    bookings = obj.bookings.filter(status=ClassBooking.STATUS_BOOKED).select_related('member')
    form = None
    can_manage = _can_manage(request.user)

    if can_manage and request.method == 'POST':
        form = ClassBookingForm(request.POST, group_class=obj)
        if form.is_valid():
            ClassBooking.objects.create(
                group_class=obj,
                member=form.cleaned_data['member'],
                notes=form.cleaned_data.get('notes') or '',
                booked_by=request.user,
                status=ClassBooking.STATUS_BOOKED,
            )
            messages.success(request, 'Member booked.')
            return redirect('classes:class_detail', pk=obj.pk)
    elif can_manage:
        form = ClassBookingForm(group_class=obj)

    return render(
        request,
        'classes/class_detail.html',
        {
            'group_class': obj,
            'bookings': bookings,
            'form': form,
            'can_manage': can_manage,
        },
    )


@login_required
@require_http_methods(['POST'])
def booking_cancel(request, pk):
    if not _can_manage(request.user):
        raise PermissionDenied
    booking = get_object_or_404(ClassBooking, pk=pk)
    booking.status = ClassBooking.STATUS_CANCELLED
    booking.save(update_fields=['status'])
    messages.success(request, 'Booking cancelled.')
    return redirect('classes:class_detail', pk=booking.group_class_id)


@login_required
def booking_list(request):
    if not _can_view(request.user):
        raise PermissionDenied
    qs = (
        ClassBooking.objects.filter(status=ClassBooking.STATUS_BOOKED)
        .select_related('member', 'group_class', 'group_class__instructor')
        .order_by('group_class__session_date', 'group_class__start_time')
    )
    date_from = request.GET.get('date_from')
    if date_from:
        qs = qs.filter(group_class__session_date__gte=date_from)
    else:
        qs = qs.filter(group_class__session_date__gte=date.today())
    page = Paginator(qs, 30).get_page(request.GET.get('page'))
    return render(
        request,
        'classes/booking_list.html',
        {'page_obj': page, 'bookings': page, 'can_manage': _can_manage(request.user)},
    )
