"""Phase 5: employee directory and staff shift timesheets."""

from __future__ import annotations

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import has_model_permission
from members.forms import EmployeeForm, StaffShiftForm
from members.models import Employee, StaffShift
from members.utils.client_messages import client_safe_error


def _can_view_employees(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Employee', 'view')
        or has_model_permission(user, 'Member', 'view')
    )


def _can_manage_employees(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Employee', 'add')
        or has_model_permission(user, 'Employee', 'change')
    )


def _can_view_shifts(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'StaffShift', 'view')
        or has_model_permission(user, 'Employee', 'view')
        or has_model_permission(user, 'Member', 'view')
    )


def _can_manage_shifts(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'StaffShift', 'add')
        or has_model_permission(user, 'StaffShift', 'change')
        or has_model_permission(user, 'Employee', 'change')
    )


@login_required
@require_http_methods(['GET'])
def employee_list(request):
    if not _can_view_employees(request.user):
        raise PermissionDenied('You do not have permission to view staff.')

    # Default: show active + inactive so Deactivate flips the row to Activate.
    # ?active=1 = active staff only. Legacy ?all=1 still means include inactive (all).
    active_only = request.GET.get('active') == '1' and request.GET.get('all') != '1'
    job_role = (request.GET.get('role') or '').strip()
    search = (request.GET.get('search') or '').strip()

    qs = Employee.objects.all().order_by('name')
    if active_only:
        qs = qs.filter(is_active=True)
    if job_role:
        qs = qs.filter(job_role=job_role)
    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(phone__icontains=search)
            | Q(email__icontains=search)
            | Q(activities__icontains=search)
        )

    paginator = Paginator(qs, 40)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'members/staff/employee_list.html',
        {
            'page_obj': page_obj,
            'active_only': active_only,
            'job_role': job_role,
            'search': search,
            'job_role_choices': Employee.JOB_ROLE_CHOICES,
            'can_manage': _can_manage_employees(request.user),
            'trainer_count': Employee.objects.filter(
                is_active=True, job_role=Employee.JOB_TRAINER
            ).count(),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def employee_create(request):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to add staff.')

    form = EmployeeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            emp = form.save()
            messages.success(request, f'Added staff member “{emp.name}”.')
            return redirect('members:employee_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='add this staff member'))

    return render(
        request,
        'members/staff/employee_form.html',
        {'form': form, 'title': 'Add staff member'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def employee_edit(request, pk):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to edit staff.')

    employee = get_object_or_404(Employee, pk=pk)
    form = EmployeeForm(request.POST or None, instance=employee)
    if request.method == 'POST' and form.is_valid():
        try:
            emp = form.save()
            messages.success(request, f'Updated “{emp.name}”.')
            return redirect('members:employee_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='update this staff member'))

    return render(
        request,
        'members/staff/employee_form.html',
        {'form': form, 'title': f'Edit {employee.name}', 'employee': employee},
    )


@login_required
@require_http_methods(['POST'])
def employee_toggle_active(request, pk):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to update staff.')

    employee = get_object_or_404(Employee, pk=pk)
    employee.is_active = not employee.is_active
    employee.save(update_fields=['is_active', 'updated_at'])
    state = 'active' if employee.is_active else 'inactive'
    messages.success(request, f'“{employee.name}” is now {state}.')
    # Full list so the row stays visible with Activate / Deactivate.
    return redirect('members:employee_list')


@login_required
@require_http_methods(['GET'])
def staff_shift_list(request):
    if not _can_view_shifts(request.user):
        raise PermissionDenied('You do not have permission to view staff shifts.')

    date_from = (request.GET.get('from') or '').strip()
    date_to = (request.GET.get('to') or '').strip()
    employee_id = (request.GET.get('employee') or '').strip()

    qs = StaffShift.objects.select_related('employee', 'recorded_by').order_by(
        '-work_date', '-start_time'
    )
    today = timezone.now().date()
    if not date_from and not date_to:
        date_from = (today - timedelta(days=13)).isoformat()
        date_to = today.isoformat()

    try:
        if date_from:
            qs = qs.filter(work_date__gte=date.fromisoformat(date_from))
    except ValueError:
        date_from = ''
    try:
        if date_to:
            qs = qs.filter(work_date__lte=date.fromisoformat(date_to))
    except ValueError:
        date_to = ''

    if employee_id.isdigit():
        qs = qs.filter(employee_id=int(employee_id))

    paginator = Paginator(qs, 50)
    page_obj = paginator.get_page(request.GET.get('page'))

    return render(
        request,
        'members/staff/shift_list.html',
        {
            'page_obj': page_obj,
            'date_from': date_from,
            'date_to': date_to,
            'employee_id': employee_id,
            'employees': Employee.objects.filter(is_active=True).order_by('name'),
            'can_manage': _can_manage_shifts(request.user),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def staff_shift_create(request):
    if not _can_manage_shifts(request.user):
        raise PermissionDenied('You do not have permission to record staff shifts.')

    initial = {'work_date': timezone.now().date()}
    emp = (request.GET.get('employee') or '').strip()
    if emp.isdigit():
        initial['employee'] = int(emp)

    form = StaffShiftForm(request.POST or None, initial=initial if request.method == 'GET' else None)
    if request.method == 'POST' and form.is_valid():
        try:
            shift = form.save(commit=False)
            shift.recorded_by = request.user
            shift.save()
            messages.success(
                request,
                f'Shift saved for {shift.employee.name} on {shift.work_date}.',
            )
            return redirect('members:staff_shift_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='save this shift'))

    return render(
        request,
        'members/staff/shift_form.html',
        {'form': form, 'title': 'Record staff shift'},
    )


@login_required
@require_http_methods(['GET', 'POST'])
def staff_shift_edit(request, pk):
    if not _can_manage_shifts(request.user):
        raise PermissionDenied('You do not have permission to edit staff shifts.')

    shift = get_object_or_404(StaffShift, pk=pk)
    form = StaffShiftForm(request.POST or None, instance=shift)
    if request.method == 'POST' and form.is_valid():
        try:
            shift = form.save()
            messages.success(request, 'Shift updated.')
            return redirect('members:staff_shift_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='update this shift'))

    return render(
        request,
        'members/staff/shift_form.html',
        {'form': form, 'title': 'Edit staff shift', 'shift': shift},
    )
