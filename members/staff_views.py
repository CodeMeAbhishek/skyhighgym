"""Phase 5: employee directory and staff shift timesheets."""

from __future__ import annotations

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import (
    has_model_permission,
    JOB_ROLE_TO_RBAC_ROLE,
    _JOB_ROLE_PERMISSIONS,
    MATRIX_ACTIONS,
)
from members.forms import EmployeeForm, StaffShiftForm
from members.models import Employee, EmployeeInvite, Role, StaffShift
from members.utils.employee_attendance import attendance_workbook, build_attendance_rows
from members.utils.client_messages import client_safe_error

INVITE_FLOW_RETIRED_MESSAGE = (
    'Staff sign-in uses email and your 10-digit mobile number as the password. '
    'Ask the gym owner to use Create login on your staff profile, then Activate login '
    'when you should be able to sign in. Invite links are no longer used.'
)


def _can_view_employees(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'Employee', 'view')


def _can_manage_employees(user) -> bool:
    return (
        user.is_superuser
        or has_model_permission(user, 'Employee', 'add')
        or has_model_permission(user, 'Employee', 'change')
    )


def _can_view_shifts(user) -> bool:
    """Employee Attendance page — StaffShift.view only (Access Control SSOT)."""
    return (
        user.is_superuser
        or has_model_permission(user, 'StaffShift', 'view')
    )


def _can_manage_shifts(user) -> bool:
    """Record / edit manual shifts — StaffShift add/change only."""
    return (
        user.is_superuser
        or has_model_permission(user, 'StaffShift', 'add')
        or has_model_permission(user, 'StaffShift', 'change')
    )


@login_required
@require_http_methods(['GET'])
def employee_list(request):
    if not _can_view_employees(request.user):
        raise PermissionDenied('You do not have permission to view staff.')

    # ?active=1 = staff whose login is on. Legacy ?all=1 still means everyone.
    active_only = request.GET.get('active') == '1' and request.GET.get('all') != '1'
    job_role = (request.GET.get('role') or '').strip()
    search = (request.GET.get('search') or '').strip()

    qs = Employee.objects.select_related('user').order_by('name')
    if active_only:
        qs = qs.filter(user__is_active=True)
    if job_role:
        qs = qs.filter(Employee.role_q(job_role))
    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(phone__icontains=search)
            | Q(email__icontains=search)
            | Q(activities__icontains=search)
        )

    paginator = Paginator(qs, 40)
    page_obj = paginator.get_page(request.GET.get('page'))

    # Mark protected employees (owners / developers) — no deactivate/delete/Essl block
    for emp in page_obj.object_list:
        emp.is_protected = _employee_is_protected(emp)

    from members.models import GymProfileSettings
    gym = GymProfileSettings.load()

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
            'can_delete': (
                request.user.is_superuser
                or has_model_permission(request.user, 'Employee', 'delete')
            ),
            'trainer_count': Employee.objects.filter(
                is_active=True
            ).filter(Employee.trainer_q()).count(),
            'allow_push_fingerprint': bool(gym.allow_push_fingerprint),
        },
    )


def _employee_is_protected(employee: Employee) -> bool:
    """Owners and developer accounts cannot be deactivated, deleted, or Essl-blocked."""
    from gym_manager.brand import is_developer_account
    if employee.has_job_role(Employee.JOB_GYM_OWNER):
        return True
    u = employee.user
    return bool(u and (u.is_superuser or is_developer_account(u)))


def _employee_snapshot(emp: Employee) -> dict:
    user = emp.user
    return {
        'name': emp.name,
        'phone': emp.phone,
        'email': emp.email,
        'job_roles': emp.get_job_role_slugs(),
        'employee_type': emp.employee_type,
        'activities': emp.activities,
        'is_active': emp.is_active,
        'login_active': bool(user and user.is_active),
        'is_device_blocked': bool(emp.is_device_blocked),
    }


def _audit_employee(request, emp_pk, action, before=None, after=None, reason=''):
    from members.audit_utils import log_audit
    log_audit('Employee', emp_pk, action, before_data=before, after_data=after,
              request=request, reason=reason)


def _upload_employee_media(request, emp):
    # Upload photo and/or ID proof to Cloudinary if new files were provided.
    from members.utils.employee_photos import save_employee_photo, save_employee_proof
    if 'photo' in request.FILES:
        ok, err = save_employee_photo(emp, request.FILES['photo'])
        if not ok:
            messages.warning(request, f'Photo not saved to cloud: {err}')
    if 'id_proof' in request.FILES:
        ok, err = save_employee_proof(emp, request.FILES['id_proof'])
        if not ok:
            messages.warning(request, f'ID proof not saved to cloud: {err}')


@login_required
@require_http_methods(['GET', 'POST'])
def employee_create(request):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to add staff.')

    form = EmployeeForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        try:
            emp = form.save(commit=False)
            emp.is_active = True
            emp.save()
            form.save_m2m()
            _upload_employee_media(request, emp)

            # Auto-create login: email + password = mobile. It stays off until Activate login.
            from members.utils.employee_login import (
                employee_password_from_phone,
                ensure_employee_login,
            )
            password = employee_password_from_phone(emp.phone)
            ensure_employee_login(emp, requested_by=request.user)
            emp.refresh_from_db()
            _audit_employee(request, emp.pk, 'CREATE', after=_employee_snapshot(emp), reason='Add staff')
            messages.success(
                request,
                f'Added “{emp.name}”. Login email: {emp.email} · Password: {password} '
                f'(no email sent). Login is off — use ⋮ → Activate login when they should sign in. '
                f'Use ⋮ → Add to Essl when ready for the readers.',
            )

            return redirect('members:employee_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='add this staff member'))

    return render(
        request,
        'members/staff/employee_form.html',
        {
            'form': form,
            'title': 'Add staff member',
            'login_hint': (
                'A login is created automatically (email + mobile number as password) but stays off. '
                'Turn it on later from Staff → ⋮ → Activate login. No invite email is sent.'
            ),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def employee_edit(request, pk):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to edit staff.')

    from members.utils.employee_photos import employee_photo_display_url, employee_proof_display_url

    employee = get_object_or_404(Employee, pk=pk)
    before = _employee_snapshot(employee)
    form = EmployeeForm(request.POST or None, request.FILES or None, instance=employee)

    def _edit_context(extra_emp=None):
        emp = extra_emp or employee
        return {
            'form': form,
            'title': f'Edit {emp.name}',
            'employee': emp,
            'photo_url': employee_photo_display_url(emp),
            'proof_url': employee_proof_display_url(emp),
            'proof_filename': emp.id_proof_filename or (
                emp.id_proof.name.split('/')[-1] if emp.id_proof else ''
            ),
        }

    if request.method == 'POST' and form.is_valid():
        try:
            emp = form.save()
            _upload_employee_media(request, emp)
            if emp.user_id:
                try:
                    from members.utils.employee_login import sync_employee_user_credentials
                    sync_employee_user_credentials(emp)
                except ValueError as exc:
                    messages.error(request, client_safe_error(exc, action='update login for this staff member'))
                    return render(request, 'members/staff/employee_form.html', _edit_context(emp))
                try:
                    from members.enhanced_permissions import assign_role_for_employee
                    assign_role_for_employee(emp)
                except Exception:
                    pass
            emp.refresh_from_db()
            _audit_employee(request, emp.pk, 'UPDATE', before=before, after=_employee_snapshot(emp),
                            reason='Edit staff')
            messages.success(request, f'Updated “{emp.name}”.')
            return redirect('members:employee_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='update this staff member'))

    return render(request, 'members/staff/employee_form.html', _edit_context())


@login_required
@require_http_methods(['POST'])
def employee_toggle_active(request, pk):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to update staff.')

    """Activate / Deactivate login only — staff record and Essl access are untouched."""
    employee = get_object_or_404(Employee, pk=pk)
    if _employee_is_protected(employee):
        raise PermissionDenied('Owner and developer accounts cannot be deactivated.')
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    user = employee.user
    if user is None:
        msg = f'“{employee.name}” has no login yet. Create login first (needs email + mobile).'
        if is_ajax:
            return JsonResponse({'ok': False, 'msg': msg}, status=400)
        messages.error(request, msg)
        return redirect('members:employee_list')

    before = _employee_snapshot(employee)
    user.is_active = not user.is_active
    user.save(update_fields=['is_active'])
    if user.is_active:
        # Legacy rows from the old combined Deactivate: login on means staff on too.
        if not employee.is_active:
            employee.is_active = True
            employee.save(update_fields=['is_active', 'updated_at'])
        try:
            from members.enhanced_permissions import assign_role_for_employee
            assign_role_for_employee(employee)
        except Exception:
            pass
        msg = f'Login turned on for “{employee.name}”. They can sign in with {user.email or user.username}.'
    else:
        from members.models import MobileStaffToken
        MobileStaffToken.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=timezone.now())
        msg = f'Login turned off for “{employee.name}”. Staff record and Essl access are unchanged.'
    _audit_employee(request, employee.pk, 'UPDATE', before=before, after=_employee_snapshot(employee),
                    reason='Activate login' if user.is_active else 'Deactivate login')

    if is_ajax:
        return JsonResponse({'ok': True, 'login_active': user.is_active, 'msg': msg})
    messages.success(request, msg)
    return redirect('members:employee_list')


@login_required
@require_http_methods(['POST'])
def employee_delete(request, pk):
    if not (request.user.is_superuser or has_model_permission(request.user, 'Employee', 'delete')):
        raise PermissionDenied('You do not have permission to delete staff.')

    employee = get_object_or_404(Employee, pk=pk)
    if _employee_is_protected(employee):
        raise PermissionDenied('Owner and developer accounts cannot be deleted.')
    name = employee.name
    emp_pk = employee.pk
    before = _employee_snapshot(employee)
    from members.utils.employee_device_access import remove_employee_from_readers
    try:
        reader_note = remove_employee_from_readers(employee)
    except Exception as exc:  # noqa: BLE001
        reader_note = f' Readers not updated ({client_safe_error(exc, action="remove from Essl")}).'

    user = employee.user
    employee.delete()
    login_note = ''
    if user is not None:
        user.delete()
        login_note = ' Login removed.'
    _audit_employee(request, emp_pk, 'DELETE', before=before, reason=f'Delete staff.{reader_note}')
    messages.success(request, f'“{name}” has been permanently deleted.{login_note}{reader_note}')
    return redirect('members:employee_list')


@login_required
@require_http_methods(['GET', 'POST'])
def employee_create_login(request, pk):
    """Create login for existing staff: email + mobile password (no invite email)."""
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to manage employee accounts.')

    employee = get_object_or_404(Employee, pk=pk)
    if request.method == 'GET':
        return render(request, 'members/staff/employee_create_login.html', {
            'employee': employee,
        })

    if employee.user_id:
        messages.info(
            request,
            f'{employee.name} already has a login ({employee.user.email or employee.user.username}).',
        )
        return redirect('members:employee_list')

    try:
        from members.utils.employee_login import (
            employee_password_from_phone,
            ensure_employee_login,
        )
        password = employee_password_from_phone(employee.phone)
        before = _employee_snapshot(employee)
        ensure_employee_login(employee, requested_by=request.user)
        employee.refresh_from_db()
        _audit_employee(request, employee.pk, 'UPDATE', before=before, after=_employee_snapshot(employee),
                        reason='Create login')
        messages.success(
            request,
            f'Login created for {employee.name}. Email: {employee.email} · '
            f'Password: {password} (no email sent). Login is off — use ⋮ → Activate login '
            f'when they should sign in.',
        )
    except Exception as exc:  # noqa: BLE001
        messages.error(request, client_safe_error(exc, action='create this login'))
    return redirect('members:employee_list')


@login_required
@require_http_methods(['POST'])
def employee_device_action(request, pk):
    """Essl actions for staff: enroll / block / unblock (owners excluded)."""
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to manage staff device access.')

    employee = get_object_or_404(Employee, pk=pk)
    if _employee_is_protected(employee):
        raise PermissionDenied('Owner accounts cannot be blocked or removed from Essl here.')

    action = (request.POST.get('action') or '').strip().upper()
    before = _employee_snapshot(employee)
    try:
        from members.utils.employee_device_access import (
            block_employee_from_readers,
            push_employee_to_readers,
            unblock_employee_on_readers,
        )
        if action == 'ENROLL':
            queued = push_employee_to_readers(employee, include_biodata=False)
            messages.success(
                request,
                f'Queued “Add to Essl” for {employee.name}'
                + (f' ({queued} command(s)).' if queued else ' (software only — live push off).'),
            )
        elif action == 'BLOCK':
            queued = block_employee_from_readers(employee)
            messages.success(
                request,
                f'Blocked {employee.name} from Essl'
                + (f' ({queued} reader(s)).' if queued else ' (software flag set).'),
            )
        elif action == 'UNBLOCK':
            queued = unblock_employee_on_readers(employee)
            messages.success(
                request,
                f'Unblocked {employee.name} on Essl'
                + (f' ({queued} command(s)).' if queued else ' (software only — live push off).'),
            )
        else:
            messages.error(request, 'Unknown device action.')
            return redirect('members:employee_list')
        employee.refresh_from_db()
        _audit_employee(request, employee.pk, 'UPDATE', before=before, after=_employee_snapshot(employee),
                        reason=f'Essl {action.lower()}')
    except Exception as exc:  # noqa: BLE001
        messages.error(request, client_safe_error(exc, action='update Essl access'))
    return redirect('members:employee_list')


def _parse_attendance_dates(request):
    date_from = (request.GET.get('from') or '').strip()
    date_to = (request.GET.get('to') or '').strip()
    today = timezone.localdate()
    if not date_from and not date_to:
        date_from = (today - timedelta(days=13)).isoformat()
        date_to = today.isoformat()
    parsed_from = None
    parsed_to = None
    try:
        if date_from:
            parsed_from = date.fromisoformat(date_from)
    except ValueError:
        date_from = ''
    try:
        if date_to:
            parsed_to = date.fromisoformat(date_to)
    except ValueError:
        date_to = ''
    return date_from, date_to, parsed_from, parsed_to


def _attendance_filters(request):
    date_from, date_to, parsed_from, parsed_to = _parse_attendance_dates(request)
    return {
        'date_from': date_from,
        'date_to': date_to,
        'parsed_from': parsed_from,
        'parsed_to': parsed_to,
        'employee_id': (request.GET.get('employee') or '').strip(),
        'emp_type': (request.GET.get('type') or '').strip(),
        'query': (request.GET.get('q') or '').strip(),
    }


def _xlsx_response(content: bytes, filename: str) -> HttpResponse:
    response = HttpResponse(
        content,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
@require_http_methods(['GET'])
def staff_attendance_single(request):
    if not _can_view_shifts(request.user):
        raise PermissionDenied('You do not have permission to view staff shifts.')
    from members.utils.owner_export import gate_owner_otp_file_export

    gated = gate_owner_otp_file_export(request)
    if gated is not None:
        return gated
    filters = _attendance_filters(request)
    employee_id = filters['employee_id']
    if not employee_id.isdigit():
        messages.error(request, 'Choose one staff member to download single attendance.')
        return redirect('members:staff_shift_list')
    rows = build_attendance_rows(
        date_from=filters['parsed_from'],
        date_to=filters['parsed_to'],
        employee_id=employee_id,
        emp_type=filters['emp_type'],
        query=filters['query'],
    )
    employee = Employee.objects.filter(pk=int(employee_id)).first()
    slug = (employee.name if employee else 'staff').replace(' ', '-')
    filename = f'employee-attendance-{slug}-{filters["date_from"]}-{filters["date_to"]}.xlsx'
    return _xlsx_response(attendance_workbook(rows), filename)


@login_required
@require_http_methods(['GET'])
def staff_attendance_multiple(request):
    if not _can_view_shifts(request.user):
        raise PermissionDenied('You do not have permission to view staff shifts.')
    from members.utils.owner_export import gate_owner_otp_file_export

    gated = gate_owner_otp_file_export(request)
    if gated is not None:
        return gated
    filters = _attendance_filters(request)
    raw_ids = request.GET.getlist('employees')
    employee_ids = [int(value) for value in raw_ids if str(value).isdigit()]
    rows = build_attendance_rows(
        date_from=filters['parsed_from'],
        date_to=filters['parsed_to'],
        employee_id='' if employee_ids else filters['employee_id'],
        emp_type=filters['emp_type'],
        query=filters['query'],
        employee_ids=employee_ids or None,
    )
    filename = f'employee-attendance-multiple-{filters["date_from"]}-{filters["date_to"]}.xlsx'
    return _xlsx_response(attendance_workbook(rows), filename)


@login_required
@require_http_methods(['GET'])
def staff_shift_list(request):
    if not _can_view_shifts(request.user):
        raise PermissionDenied('You do not have permission to view staff shifts.')

    filters = _attendance_filters(request)
    date_from = filters['date_from']
    date_to = filters['date_to']
    employee_id = filters['employee_id']
    emp_type = filters['emp_type']
    query = filters['query']

    qs = StaffShift.objects.select_related('employee', 'recorded_by').order_by(
        '-work_date', '-start_time'
    )
    if filters['parsed_from']:
        qs = qs.filter(work_date__gte=filters['parsed_from'])
    if filters['parsed_to']:
        qs = qs.filter(work_date__lte=filters['parsed_to'])
    if employee_id.isdigit():
        qs = qs.filter(employee_id=int(employee_id))
    if emp_type in (
        Employee.EMPLOYEE_TYPE_FULL_TIME,
        Employee.EMPLOYEE_TYPE_SHIFT_TIME,
    ):
        qs = qs.filter(employee__employee_type=emp_type)
    if query:
        qs = qs.filter(employee__name__icontains=query)

    attendance_rows = build_attendance_rows(
        date_from=filters['parsed_from'],
        date_to=filters['parsed_to'],
        employee_id=employee_id,
        emp_type=emp_type,
        query=query,
    )
    total_minutes = sum(row['minutes'] for row in attendance_rows)
    full_time_logs = sum(
        1 for row in attendance_rows
        if row['employee_type'] == Employee.EMPLOYEE_TYPE_FULL_TIME
    )
    shift_time_logs = sum(
        1 for row in attendance_rows
        if row['employee_type'] == Employee.EMPLOYEE_TYPE_SHIFT_TIME
    )

    staff_counts = {
        'full_time': Employee.objects.filter(
            is_active=True, employee_type=Employee.EMPLOYEE_TYPE_FULL_TIME
        ).count(),
        'shift_time': Employee.objects.filter(
            is_active=True, employee_type=Employee.EMPLOYEE_TYPE_SHIFT_TIME
        ).count(),
    }

    paginator = Paginator(attendance_rows, 50)
    page_obj = paginator.get_page(request.GET.get('page'))
    shift_page = Paginator(qs, 50).get_page(request.GET.get('shift_page'))

    return render(
        request,
        'members/staff/shift_list.html',
        {
            'page_obj': page_obj,
            'shift_page': shift_page,
            'date_from': date_from,
            'date_to': date_to,
            'employee_id': employee_id,
            'emp_type': emp_type,
            'query': query,
            'employees': Employee.objects.filter(is_active=True).order_by('name'),
            'can_manage': _can_manage_shifts(request.user),
            'analytics_total_hours': round(total_minutes / 60.0, 1) if total_minutes else 0,
            'analytics_full_time_logs': full_time_logs,
            'analytics_shift_time_logs': shift_time_logs,
            'analytics_log_count': len(attendance_rows),
            'staff_counts': staff_counts,
            'attendance_query': request.GET.urlencode(),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def staff_shift_create(request):
    if not _can_manage_shifts(request.user):
        raise PermissionDenied('You do not have permission to record staff shifts.')

    initial = {'work_date': timezone.now().date()}
    emp = (request.GET.get('employee') or '').strip()
    emp_obj = None
    if emp.isdigit():
        initial['employee'] = int(emp)
        emp_obj = Employee.objects.filter(pk=int(emp)).first()
        if emp_obj and emp_obj.is_shift_time and emp_obj.shift1_in_time:
            initial['start_time'] = emp_obj.shift1_in_time
            if emp_obj.shift1_out_time:
                initial['end_time'] = emp_obj.shift1_out_time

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

    shift_defaults = {
        str(e.pk): {
            'type': e.employee_type,
            'type_label': e.get_employee_type_display(),
            'shift1_in': e.shift1_in_time.strftime('%H:%M') if e.shift1_in_time else '',
            'shift1_out': e.shift1_out_time.strftime('%H:%M') if e.shift1_out_time else '',
            'shift2_in': e.shift2_in_time.strftime('%H:%M') if e.shift2_in_time else '',
            'shift2_out': e.shift2_out_time.strftime('%H:%M') if e.shift2_out_time else '',
        }
        for e in Employee.objects.filter(is_active=True).only(
            'pk', 'employee_type',
            'shift1_in_time', 'shift1_out_time',
            'shift2_in_time', 'shift2_out_time',
        )
    }

    return render(
        request,
        'members/staff/shift_form.html',
        {
            'form': form,
            'title': 'Record staff shift',
            'shift_defaults_json': shift_defaults,
        },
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

    shift_defaults = {
        str(e.pk): {
            'type': e.employee_type,
            'type_label': e.get_employee_type_display(),
            'shift1_in': e.shift1_in_time.strftime('%H:%M') if e.shift1_in_time else '',
            'shift1_out': e.shift1_out_time.strftime('%H:%M') if e.shift1_out_time else '',
            'shift2_in': e.shift2_in_time.strftime('%H:%M') if e.shift2_in_time else '',
            'shift2_out': e.shift2_out_time.strftime('%H:%M') if e.shift2_out_time else '',
        }
        for e in Employee.objects.filter(is_active=True).only(
            'pk', 'employee_type',
            'shift1_in_time', 'shift1_out_time',
            'shift2_in_time', 'shift2_out_time',
        )
    }
    return render(
        request,
        'members/staff/shift_form.html',
        {
            'form': form,
            'title': 'Edit staff shift',
            'shift': shift,
            'shift_defaults_json': shift_defaults,
        },
    )


# ---------------------------------------------------------------------------
# Access Control page (like GymOWL /employees/access-control)
# ---------------------------------------------------------------------------

# Ordered list of (model_name, display_label) for the permission matrix rows
_PERM_MODELS = [
    ('Member',             'Members'),
    ('PaymentHistory',     'Payments & Billing'),
    ('MemberMembership',   'Memberships'),
    ('MembershipPackage',  'Membership Packages'),
    ('MemberPlan',         'Pricing Plans'),
    ('Lead',               'CRM / Leads'),
    ('Employee',           'Team / Employees'),
    ('StaffShift',         'Staff Shifts'),
    ('Expense',            'Expenses'),
    ('Coupon',             'Coupons / Discounts'),
    ('MemberReportCard',   'Report Cards'),
    ('AttendanceRecord',   'Attendance'),
    ('AuditLog',           'Audit Log'),
    ('ActivityLog',        'Activity Log'),
]

# Actions shown per module (column headers).
# Sheet/CSV/Excel downloads are owner+developer + OTP only — never an Access Control tick.
_PERM_ACTIONS = [
    'view', 'add', 'change', 'delete', 'audit',
    'renew', 'edit_profile', 'change_reg_no', 'refund', 'invoice', 'discount', 'split_payment',
    'collect_dues', 'upgrade', 'transfer', 'freeze', 'addon',
    'convert', 'generate', 'email', 'bulk_email', 'manage',
    'sale', 'schedule_followup', 'followup_done', 'followup_response',
    'bulk_assign', 'send_sms',
]

# Human-readable labels for action columns
_ACTION_LABELS = {
    'view': 'View', 'add': 'Add', 'change': 'Edit', 'delete': 'Delete',
    'audit': 'Audit', 'renew': 'Renew',
    'edit_profile': 'Edit Profile', 'change_reg_no': 'Change Reg No', 'refund': 'Refund', 'invoice': 'Invoice',
    'discount': 'Discount', 'split_payment': 'Split Payment',
    'collect_dues': 'Collect Dues',
    'upgrade': 'Upgrade', 'transfer': 'Transfer', 'freeze': 'Freeze', 'addon': 'Add-on Days',
    'convert': 'Convert', 'generate': 'Generate',
    'email': 'Email', 'bulk_email': 'Bulk Email', 'manage': 'Manage',
    'sale': 'Sale', 'schedule_followup': 'Schedule Follow-up',
    'followup_done': 'Follow-up Done', 'followup_response': 'Follow-up Response',
    'bulk_assign': 'Bulk Assign', 'send_sms': 'Send SMS',
}

# Job roles shown in the tab switcher (excludes developer/legacy roles)
_JOB_ROLE_DISPLAY = [
    ('gym_owner',        'Gym Owner'),
    ('branch_manager',   'Branch Manager'),
    ('front_desk',       'Front Desk'),
    ('sales_consultant', 'Sales Consultant'),
    ('receptionist',     'Receptionist'),
    ('diet_consultant',  'Diet Consultant'),
    ('personal_trainer', 'Personal Trainer'),
    ('general_trainer',  'General Trainer'),
    ('housekeeping',     'Housekeeping'),
]


def _build_matrix_for_role(role):
    """Return dict: {model_name: {action: bool}} from Role.permissions JSON."""
    perms = role.permissions or {}
    matrix = {}
    for model_name, _ in _PERM_MODELS:
        model_perms = perms.get(model_name) or {}
        matrix[model_name] = {action: bool(model_perms.get(action, False)) for action in _PERM_ACTIONS}
    return matrix


@login_required
@require_http_methods(['GET', 'POST'])
def access_control(request):
    """
    Access Control page — per-job-role permission matrix editor.
    Only accessible to users with Role.manage or Employee.change permission,
    or superusers.
    """
    can_edit = (
        request.user.is_superuser
        or has_model_permission(request.user, 'Role', 'manage')
        or has_model_permission(request.user, 'Employee', 'change')
    )
    if not can_edit:
        raise PermissionDenied('You do not have permission to manage Access Control.')

    # Which tab is active?
    selected_slug = request.POST.get('role_slug') or request.GET.get('role', _JOB_ROLE_DISPLAY[0][0])
    # Find the RBAC role name for the selected slug
    rbac_role_name = JOB_ROLE_TO_RBAC_ROLE.get(selected_slug)

    role_obj = None
    if rbac_role_name:
        role_obj = Role.objects.filter(name=rbac_role_name).first()
        if role_obj is None:
            # Auto-create the role if missing (seed_job_role_roles not yet run)
            from members.enhanced_permissions import seed_job_role_roles
            seed_job_role_roles()
            role_obj = Role.objects.filter(name=rbac_role_name).first()

    if request.method == 'POST' and role_obj:
        # Every verb is stored explicitly: an omitted key would fall back to its
        # parent (EXTENDED_FALLBACK) and grant what the page shows as unticked.
        new_perms = {}
        for model_name, _ in _PERM_MODELS:
            new_perms[model_name] = {
                action: f'{model_name}__{action}' in request.POST for action in _PERM_ACTIONS
            }
            # Exports are never staff-grantable; clear leftover Export ticks from older saves.
            new_perms[model_name]['export'] = False

        # Guard: empty/all-deny POST (e.g. accidental Save with no boxes) used to
        # wipe desk roles and hide the whole sidebar for staff.
        any_grant = any(
            bool(v)
            for model_perms in new_perms.values()
            for v in (model_perms or {}).values()
        )
        if not any_grant:
            messages.error(
                request,
                f'Not saved — that would remove every permission for "{rbac_role_name}". '
                f'Tick at least View (or Restore defaults), then save again.',
            )
            return redirect(f'{request.path}?role={selected_slug}')

        before_perms = dict(role_obj.permissions or {})
        shown_models = {m for m, _ in _PERM_MODELS}
        saved_perms = {k: v for k, v in before_perms.items() if k not in shown_models}
        saved_perms.update(new_perms)
        role_obj.permissions = saved_perms
        role_obj.save(update_fields=['permissions'])
        from members.audit_utils import log_audit
        log_audit('Role', role_obj.pk, 'UPDATE', before_data=before_perms, after_data=saved_perms,
                  request=request, reason=f'Access Control save: {rbac_role_name}')
        # Keep legacy PermissionMatrix in sync so leftover rows cannot
        # disagree with Access Control JSON (SSOT = Role.permissions).
        from members.models import PermissionMatrix
        for model_name, model_perms in new_perms.items():
            matrix, _ = PermissionMatrix.objects.get_or_create(
                role=role_obj, model_name=model_name,
            )
            matrix.can_view = bool(model_perms.get('view'))
            matrix.can_add = bool(model_perms.get('add'))
            matrix.can_change = bool(model_perms.get('change') or model_perms.get('manage'))
            matrix.can_delete = bool(model_perms.get('delete'))
            matrix.can_export = False
            matrix.can_audit = bool(model_perms.get('audit'))
            matrix.save()
        messages.success(request, f'Permissions for "{rbac_role_name}" saved.')
        return redirect(f'{request.path}?role={selected_slug}')

    # Build matrix for display
    matrix = _build_matrix_for_role(role_obj) if role_obj else {}

    return render(request, 'members/staff/access_control.html', {
        'job_roles': _JOB_ROLE_DISPLAY,
        'selected_slug': selected_slug,
        'rbac_role_name': rbac_role_name,
        'role_obj': role_obj,
        'perm_models': _PERM_MODELS,
        'perm_actions': _PERM_ACTIONS,
        'action_labels': _ACTION_LABELS,
        'matrix': matrix,
        'can_edit': can_edit,
    })


# ---------------------------------------------------------------------------
# Employee login provisioning (mobile password; invite email retired)
# ---------------------------------------------------------------------------


@login_required
@require_http_methods(['GET', 'POST'])
def employee_create_invite(request, pk):
    """
    Legacy invite URL — now creates login with mobile password (no email).

    Kept so old “Create Login” links still work.
    """
    return employee_create_login(request, pk)


@login_required
@require_http_methods(['POST'])
def employee_resend_invite(request, pk):
    """Legacy bookmark — invite email is retired; no outbound mail."""
    if not (request.user.is_superuser or has_model_permission(request.user, 'Employee', 'change')):
        raise PermissionDenied('You do not have permission to manage employee accounts.')

    get_object_or_404(Employee, pk=pk)
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    retired_msg = INVITE_FLOW_RETIRED_MESSAGE

    EmployeeInvite.objects.filter(
        employee_id=pk, status=EmployeeInvite.PENDING
    ).update(status=EmployeeInvite.EXPIRED)

    if is_ajax:
        return JsonResponse({'ok': False, 'error': retired_msg}, status=410)
    messages.info(request, retired_msg)
    return redirect('members:employee_list')


def employee_accept_invite(request, token):
    """Legacy invite URL — retired; never provisions or activates staff."""

    invite = (
        EmployeeInvite.objects.select_related('employee')
        .filter(token=token)
        .order_by('-created_at')
        .first()
    )
    if invite and invite.status == EmployeeInvite.PENDING:
        invite.status = EmployeeInvite.EXPIRED
        invite.save(update_fields=['status'])

    return render(
        request,
        'members/staff/invite_invalid.html',
        {'reason': INVITE_FLOW_RETIRED_MESSAGE},
    )
