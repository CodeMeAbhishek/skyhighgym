"""Group class schedule and booking views."""

from __future__ import annotations

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from members.enhanced_permissions import has_model_permission

from .forms import ClassBookingForm, GroupClassCreateForm, GroupClassForm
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


def _parse_date(raw: str):
    raw = (raw or '').strip()
    if not raw:
        return None
    try:
        parts = raw.replace('/', '-').split('-')
        if len(parts) != 3:
            return None
        if len(parts[0]) == 4:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
        return date(int(parts[2]), int(parts[1]), int(parts[0]))
    except (TypeError, ValueError):
        return None


@login_required
def class_list(request):
    if not _can_view(request.user):
        raise PermissionDenied
    today = date.today()
    show = request.GET.get('show', 'upcoming')
    session_date = _parse_date(request.GET.get('session_date') or '')
    qs = GroupClass.objects.select_related('instructor').annotate(
        active_bookings=Count(
            'bookings',
            filter=Q(
                bookings__status__in=[
                    ClassBooking.STATUS_BOOKED,
                    ClassBooking.STATUS_ATTENDED,
                ]
            ),
        ),
    )
    if session_date:
        qs = qs.filter(session_date=session_date).order_by('start_time')
    elif show == 'past':
        qs = qs.filter(session_date__lt=today).order_by('-session_date', '-start_time')
    elif show == 'all':
        qs = qs.order_by('-session_date', 'start_time')
    else:
        # Include inactive upcoming so Deactivate keeps the row with Activate.
        qs = qs.filter(session_date__gte=today).order_by(
            'session_date', 'start_time'
        )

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
            'session_date': session_date.isoformat() if session_date else '',
            'can_manage': _can_manage(request.user),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def class_add(request):
    if not _can_manage(request.user):
        raise PermissionDenied
    if request.method == 'POST':
        form = GroupClassCreateForm(request.POST)
        if form.is_valid():
            created = form.create_sessions()
            n = len(created)
            if n == 1:
                messages.success(request, f'Class “{created[0].name}” scheduled.')
                return redirect('classes:class_detail', pk=created[0].pk)
            messages.success(
                request,
                f'Scheduled {n} sessions for “{created[0].name}”.',
            )
            return redirect('classes:class_list')
    else:
        tomorrow = date.today() + timedelta(days=1)
        form = GroupClassCreateForm(
            initial={
                'start_date': tomorrow,
                'end_date': tomorrow,
                'capacity': 20,
                'is_active': True,
                'interval': '60',
            }
        )
    return render(
        request,
        'classes/class_form.html',
        {'form': form, 'title': 'Add group class', 'is_create': True},
    )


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
    return render(
        request,
        'classes/class_form.html',
        {'form': form, 'title': 'Edit group class', 'object': obj, 'is_create': False},
    )


@login_required
@require_POST
def class_toggle_status(request, pk):
    if not _can_manage(request.user):
        raise PermissionDenied
    obj = get_object_or_404(GroupClass, pk=pk)
    obj.is_active = not obj.is_active
    obj.save(update_fields=['is_active', 'updated_at'])
    label = 'activated' if obj.is_active else 'deactivated'
    messages.success(request, f'Class {label}.')
    next_url = request.POST.get('next') or ''
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('classes:class_list')


@login_required
@require_http_methods(['GET', 'POST'])
def class_detail(request, pk):
    if not _can_view(request.user):
        raise PermissionDenied
    obj = get_object_or_404(
        GroupClass.objects.select_related('instructor'),
        pk=pk,
    )
    roster = (
        obj.bookings.exclude(status=ClassBooking.STATUS_CANCELLED)
        .exclude(member__is_hidden=True)
        .select_related('member')
        .order_by('status', 'booked_at')
    )
    form = None
    can_manage = _can_manage(request.user)

    if can_manage and request.method == 'POST':
        if obj.is_past:
            messages.error(request, 'Cannot book a past class.')
            return redirect('classes:class_detail', pk=obj.pk)
        form = ClassBookingForm(request.POST, group_class=obj)
        if form.is_valid():
            status = form._resolved_status
            ClassBooking.objects.create(
                group_class=obj,
                member=form.cleaned_data['member'],
                notes=form.cleaned_data.get('notes') or '',
                booked_by=request.user,
                status=status,
            )
            if status == ClassBooking.STATUS_WAITLIST:
                messages.success(request, 'Class is full — member added to waitlist.')
            else:
                messages.success(request, 'Member booked.')
            return redirect('classes:class_detail', pk=obj.pk)
    elif can_manage and not obj.is_past:
        form = ClassBookingForm(group_class=obj)

    return render(
        request,
        'classes/class_detail.html',
        {
            'group_class': obj,
            'bookings': roster,
            'form': form,
            'can_manage': can_manage,
        },
    )


@login_required
@require_POST
def booking_cancel(request, pk):
    if not _can_manage(request.user):
        raise PermissionDenied
    booking = get_object_or_404(ClassBooking.objects.select_related('group_class'), pk=pk)
    if booking.group_class.is_past:
        messages.error(request, 'Cannot cancel bookings on a past class.')
        next_url = request.POST.get('next') or ''
        if next_url.startswith('/'):
            return redirect(next_url)
        return redirect('classes:class_detail', pk=booking.group_class_id)
    if booking.status == ClassBooking.STATUS_CANCELLED:
        messages.info(request, 'Booking already cancelled.')
        return redirect('classes:class_detail', pk=booking.group_class_id)
    booking.status = ClassBooking.STATUS_CANCELLED
    booking.save(update_fields=['status'])
    messages.success(request, 'Booking cancelled.')
    next_url = request.POST.get('next') or ''
    if next_url.startswith('/'):
        return redirect(next_url)
    return redirect('classes:class_detail', pk=booking.group_class_id)


@login_required
@require_POST
def booking_set_status(request, pk):
    """Promote waitlist, or mark attended / no-show."""
    if not _can_manage(request.user):
        raise PermissionDenied
    booking = get_object_or_404(ClassBooking.objects.select_related('group_class'), pk=pk)
    gc = booking.group_class
    action = (request.POST.get('action') or '').strip().lower()

    if action == 'promote':
        if booking.status != ClassBooking.STATUS_WAITLIST:
            messages.error(request, 'Only waitlist bookings can be promoted.')
        elif gc.is_full:
            messages.error(request, 'No open spots to promote into.')
        else:
            booking.status = ClassBooking.STATUS_BOOKED
            booking.save(update_fields=['status'])
            messages.success(request, 'Member promoted from waitlist.')
    elif action == 'attended':
        if booking.status not in (
            ClassBooking.STATUS_BOOKED,
            ClassBooking.STATUS_ATTENDED,
            ClassBooking.STATUS_NO_SHOW,
        ):
            messages.error(request, 'Mark attendance from a booked seat.')
        else:
            booking.status = ClassBooking.STATUS_ATTENDED
            booking.save(update_fields=['status'])
            messages.success(request, 'Marked attended.')
    elif action == 'no_show':
        if booking.status not in (
            ClassBooking.STATUS_BOOKED,
            ClassBooking.STATUS_ATTENDED,
            ClassBooking.STATUS_NO_SHOW,
        ):
            messages.error(request, 'Mark no-show from a booked seat.')
        else:
            booking.status = ClassBooking.STATUS_NO_SHOW
            booking.save(update_fields=['status'])
            messages.success(request, 'Marked no-show.')
    else:
        messages.error(request, 'Unknown action.')

    return redirect('classes:class_detail', pk=gc.pk)


@login_required
def booking_list(request):
    if not _can_view(request.user):
        raise PermissionDenied
    qs = (
        ClassBooking.objects.exclude(status=ClassBooking.STATUS_CANCELLED)
        .exclude(member__is_hidden=True)
        .select_related('member', 'group_class', 'group_class__instructor')
        .order_by('group_class__session_date', 'group_class__start_time')
    )
    date_from = _parse_date(request.GET.get('date_from') or '')
    q = (request.GET.get('q') or '').strip()
    if date_from:
        qs = qs.filter(group_class__session_date=date_from)
    else:
        qs = qs.filter(group_class__session_date__gte=date.today())
    if q:
        qs = qs.filter(
            Q(member__name__icontains=q)
            | Q(member__reg_no__icontains=q)
            | Q(group_class__name__icontains=q)
        )
    page = Paginator(qs, 30).get_page(request.GET.get('page'))
    return render(
        request,
        'classes/booking_list.html',
        {
            'page_obj': page,
            'bookings': page,
            'can_manage': _can_manage(request.user),
            'date_from': date_from.isoformat() if date_from else '',
            'q': q,
        },
    )
