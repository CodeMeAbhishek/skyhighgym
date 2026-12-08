"""Phase 5: employee directory and staff shift timesheets."""

from __future__ import annotations

from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from members.enhanced_permissions import (
    has_model_permission,
    JOB_ROLE_TO_RBAC_ROLE,
    _JOB_ROLE_PERMISSIONS,
    MATRIX_ACTIONS,
    EXTENDED_FALLBACK,
)
from members.forms import EmployeeForm, StaffShiftForm
from members.models import Employee, EmployeeInvite, Role, StaffShift
from members.utils.client_messages import client_safe_error


def _can_view_employees(user) -> bool:
    return user.is_superuser or has_model_permission(user, 'Employee', 'view')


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
            emp = form.save()
            _upload_employee_media(request, emp)

            # Auto-create login: email + password = mobile (owner hands credentials).
            from members.utils.employee_login import (
                employee_password_from_phone,
                ensure_employee_login,
            )
            password = employee_password_from_phone(emp.phone)
            user = ensure_employee_login(emp, requested_by=request.user)
            if user.is_active:
                login_state = 'Login is active.'
            else:
                login_state = (
                    'Login is inactive until you Activate this staff member on Team.'
                )
            messages.success(
                request,
                f'Added “{emp.name}”. Login email: {emp.email} · Password: {password} '
                f'(hand these to staff — no email sent). {login_state} '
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
                'Login is created automatically (email + mobile as password). '
                'New staff start inactive — tick Active only when they should be able to sign in, '
                'or Activate later from Team. No invite email is sent.'
            ),
        },
    )


@login_required
@require_http_methods(['GET', 'POST'])
def employee_edit(request, pk):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to edit staff.')

    employee = get_object_or_404(Employee, pk=pk)
    form = EmployeeForm(request.POST or None, request.FILES or None, instance=employee)
    if request.method == 'POST' and form.is_valid():
        try:
            emp = form.save()
            _upload_employee_media(request, emp)
            if emp.user_id:
                try:
                    from members.enhanced_permissions import assign_role_for_employee
                    assign_role_for_employee(emp)
                except Exception:
                    pass
            messages.success(request, f'Updated “{emp.name}”.')
            return redirect('members:employee_list')
        except Exception as exc:  # noqa: BLE001
            messages.error(request, client_safe_error(exc, action='update this staff member'))

    from members.utils.employee_photos import employee_photo_display_url, employee_proof_display_url
    return render(
        request,
        'members/staff/employee_form.html',
        {
            'form': form,
            'title': f'Edit {employee.name}',
            'employee': employee,
            'photo_url': employee_photo_display_url(employee),
            'proof_url': employee_proof_display_url(employee),
            'proof_filename': employee.id_proof_filename or (employee.id_proof.name.split('/')[-1] if employee.id_proof else ''),
        },
    )


@login_required
@require_http_methods(['POST'])
def employee_toggle_active(request, pk):
    if not _can_manage_employees(request.user):
        raise PermissionDenied('You do not have permission to update staff.')

    employee = get_object_or_404(Employee, pk=pk)
    if _employee_is_protected(employee):
        raise PermissionDenied('Owner and developer accounts cannot be deactivated.')
    employee.is_active = not employee.is_active
    employee.save(update_fields=['is_active', 'updated_at'])
    state = 'active' if employee.is_active else 'inactive'

    # Linked login follows staff active flag (Django rejects inactive users at login).
    login_note = ''
    if employee.user_id:
        try:
            u = employee.user
            if u.is_active != employee.is_active:
                u.is_active = employee.is_active
                u.save(update_fields=['is_active'])
            login_note = (
                ' Login enabled.' if employee.is_active else ' Login disabled.'
            )
        except Exception:
            login_note = ' (login flag not updated)'

    # Mirror member freeze/expiry: deactivate → Essl block; activate → restore.
    device_note = ''
    try:
        from members.utils.employee_device_access import (
            block_employee_from_readers,
            unblock_employee_on_readers,
        )
        if employee.phone:
            if employee.is_active:
                queued = unblock_employee_on_readers(employee)
                device_note = (
                    f' Restored on readers'
                    + (f' ({queued} cmd).' if queued else '.')
                )
            else:
                queued = block_employee_from_readers(employee)
                device_note = (
                    f' Blocked on readers'
                    + (f' ({queued} cmd).' if queued else '.')
                )
    except Exception as device_exc:  # noqa: BLE001
        device_note = f' (Essl update skipped: {device_exc})'

    employee.refresh_from_db()
    msg = f'”{employee.name}” is now {state}.{login_note}{device_note}'
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({
            'ok': True,
            'is_active': employee.is_active,
            'is_device_blocked': bool(employee.is_device_blocked),
            'msg': msg,
        })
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
    # Remove from readers when deleting (best-effort).
    try:
        from members.utils.employee_device_access import block_employee_from_readers
        if employee.phone:
            block_employee_from_readers(employee)
    except Exception:
        pass
    employee.delete()
    messages.success(request, f'”{name}” has been permanently deleted.')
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
        ensure_employee_login(employee, requested_by=request.user)
        messages.success(
            request,
            f'Login created for {employee.name}. Email: {employee.email} · '
            f'Password: {password} (hand to staff — no email sent).',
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
    except Exception as exc:  # noqa: BLE001
        messages.error(request, client_safe_error(exc, action='update Essl access'))
    return redirect('members:employee_list')


@login_required
@require_http_methods(['GET'])
def staff_shift_list(request):
    if not _can_view_shifts(request.user):
        raise PermissionDenied('You do not have permission to view staff shifts.')

    date_from = (request.GET.get('from') or '').strip()
    date_to = (request.GET.get('to') or '').strip()
    employee_id = (request.GET.get('employee') or '').strip()
    emp_type = (request.GET.get('type') or '').strip()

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
    if emp_type in (
        Employee.EMPLOYEE_TYPE_FULL_TIME,
        Employee.EMPLOYEE_TYPE_SHIFT_TIME,
    ):
        qs = qs.filter(employee__employee_type=emp_type)

    # Analytics for the filtered range (before pagination)
    shift_rows = list(qs[:2000])  # bound for safety
    total_minutes = 0
    full_time_logs = 0
    shift_time_logs = 0
    for row in shift_rows:
        mins = row.duration_minutes
        if mins:
            total_minutes += mins
        if row.employee_id and row.employee.employee_type == Employee.EMPLOYEE_TYPE_FULL_TIME:
            full_time_logs += 1
        elif row.employee_id:
            shift_time_logs += 1

    staff_counts = {
        'full_time': Employee.objects.filter(
            is_active=True, employee_type=Employee.EMPLOYEE_TYPE_FULL_TIME
        ).count(),
        'shift_time': Employee.objects.filter(
            is_active=True, employee_type=Employee.EMPLOYEE_TYPE_SHIFT_TIME
        ).count(),
    }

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
            'emp_type': emp_type,
            'employees': Employee.objects.filter(is_active=True).order_by('name'),
            'can_manage': _can_manage_shifts(request.user),
            'analytics_total_hours': round(total_minutes / 60.0, 1) if total_minutes else 0,
            'analytics_full_time_logs': full_time_logs,
            'analytics_shift_time_logs': shift_time_logs,
            'staff_counts': staff_counts,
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

# Actions shown per module (column headers)
_PERM_ACTIONS = [
    'view', 'add', 'change', 'delete', 'export', 'audit',
    'renew', 'edit_profile', 'refund', 'invoice', 'discount', 'split_payment',
    'collect_dues', 'upgrade', 'transfer', 'freeze', 'addon',
    'convert', 'generate', 'email', 'bulk_email', 'manage',
    'sale', 'schedule_followup', 'followup_done', 'followup_response',
    'bulk_assign', 'send_sms',
]

# Human-readable labels for action columns
_ACTION_LABELS = {
    'view': 'View', 'add': 'Add', 'change': 'Edit', 'delete': 'Delete',
    'export': 'Export', 'audit': 'Audit', 'renew': 'Renew',
    'edit_profile': 'Edit Profile', 'refund': 'Refund', 'invoice': 'Invoice',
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
        # Rebuild permissions JSON from checkboxes
        new_perms = {}
        base_actions = [a for a in _PERM_ACTIONS if a not in EXTENDED_FALLBACK]
        ext_actions = [a for a in _PERM_ACTIONS if a in EXTENDED_FALLBACK]
        for model_name, _ in _PERM_MODELS:
            model_perms = {}
            for action in base_actions:
                model_perms[action] = f'{model_name}__{action}' in request.POST
            for action in ext_actions:
                checked = f'{model_name}__{action}' in request.POST
                parent = EXTENDED_FALLBACK[action]
                # Unchecked extended verb + parent granted → omit key so
                # has_model_permission inherits parent (AC shows every verb).
                if not checked and model_perms.get(parent):
                    continue
                model_perms[action] = checked
            new_perms[model_name] = model_perms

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

        role_obj.permissions = new_perms
        role_obj.save(update_fields=['permissions'])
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
            matrix.can_export = bool(model_perms.get('export'))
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
    """Resend the invite email for an employee's latest pending invite (from the list page)."""
    if not (request.user.is_superuser or has_model_permission(request.user, 'Employee', 'change')):
        raise PermissionDenied('You do not have permission to manage employee accounts.')

    employee = get_object_or_404(Employee, pk=pk)
    invite = EmployeeInvite.objects.filter(
        employee=employee, status=EmployeeInvite.PENDING
    ).order_by('-created_at').first()

    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'

    if not invite:
        warn_msg = f'No pending invite found for {employee.name}. Create one first.'
        if is_ajax:
            return JsonResponse({'ok': False, 'error': warn_msg})
        messages.warning(request, warn_msg)
        return redirect('members:employee_list')

    try:
        from members.utils.invite_email import send_employee_invite_email
        sent = send_employee_invite_email(invite, request)
        if sent:
            ok_msg = f'Invite email resent to {invite.login_email}.'
            if is_ajax:
                return JsonResponse({'ok': True, 'msg': ok_msg})
            messages.success(request, ok_msg)
        else:
            warn_msg = f'Could not deliver email to {invite.login_email} — share the link manually.'
            if is_ajax:
                return JsonResponse({'ok': False, 'error': warn_msg})
            messages.warning(request, warn_msg)
    except Exception as exc:
        err_msg = f'Email error: {exc}'
        if is_ajax:
            return JsonResponse({'ok': False, 'error': err_msg})
        messages.error(request, err_msg)

    return redirect('members:employee_list')


def employee_accept_invite(request, token):
    """
    Public page — employee clicks invite link, sets their own password, gets logged in.
    """
    from django.contrib.auth import login
    from django.contrib.auth.models import User
    from django.utils import timezone

    try:
        invite = EmployeeInvite.objects.select_related('employee').get(
            token=token, status=EmployeeInvite.PENDING
        )
    except EmployeeInvite.DoesNotExist:
        return render(request, 'members/staff/invite_invalid.html', {
            'reason': 'This invite link is invalid or has already been used.'
        })

    if invite.is_expired:
        invite.status = EmployeeInvite.EXPIRED
        invite.save(update_fields=['status'])
        return render(request, 'members/staff/invite_invalid.html', {
            'reason': 'This invite link has expired. Ask your Gym Owner to generate a new one.'
        })

    employee = invite.employee

    if request.method == 'POST':
        password = request.POST.get('password', '')
        password2 = request.POST.get('password2', '')
        if len(password) < 8:
            messages.error(request, 'Password must be at least 8 characters.')
        elif password != password2:
            messages.error(request, 'Passwords do not match.')
        else:
            # Create or link User account
            username = invite.login_email.split('@')[0].lower().replace('.', '_')
            # Ensure unique username
            base_username = username
            counter = 1
            while User.objects.filter(username=username).exists():
                username = f'{base_username}{counter}'
                counter += 1

            # Accepting the invite is owner-authorized activation.
            user = User.objects.create_user(
                username=username,
                email=invite.login_email,
                password=password,
                is_staff=True,
                is_superuser=False,
                is_active=True,
            )

            # Create UserProfile for new staff account
            try:
                from members.models import UserProfile
                profile, _ = UserProfile.objects.get_or_create(
                    user=user,
                    defaults={
                        'account_type': UserProfile.ACCOUNT_STAFF,
                        'credentials_configured': True,
                    }
                )
                profile.credentials_configured = True
                profile.account_type = UserProfile.ACCOUNT_STAFF
                profile.save(update_fields=['credentials_configured', 'account_type'])
            except Exception:
                pass

            # Link employee to this user and mark staff Active (invite = activate).
            employee.user = user
            employee.is_active = True
            employee.save(update_fields=['user', 'is_active', 'updated_at'])

            # Job-role RBAC (must not skip — otherwise invitees get a bare staff login).
            try:
                from members.enhanced_permissions import assign_role_for_employee
                assign_role_for_employee(employee)
            except Exception:
                pass

            # Mark invite as accepted
            invite.status = EmployeeInvite.ACCEPTED
            invite.accepted_at = timezone.now()
            invite.save(update_fields=['status', 'accepted_at'])

            # Log them in
            from django.contrib.auth import authenticate
            user = authenticate(request, username=username, password=password)
            if user:
                login(request, user)
                messages.success(request, f'Welcome, {employee.name}! Your account is set up.')
            return redirect('landing_page')

    return render(request, 'members/staff/invite_accept.html', {
        'employee': employee,
        'invite': invite,
    })
