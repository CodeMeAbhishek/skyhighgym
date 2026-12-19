"""Create staff login accounts with phone-number passwords (no invite email)."""

from __future__ import annotations

from django.contrib.auth.models import User
from django.db import transaction

from members.utils.phone import terminal_pin

LOGIN_OFF_MESSAGE = (
    'Your login is turned off. Ask the gym owner to use Activate login on the Staff page.'
)


def login_turned_off(username: str, password: str) -> bool:
    """True when the credentials are right but the owner has not turned the login on."""
    user = User.objects.filter(username=username, is_active=False).first()
    return bool(user and user.check_password(password))


def employee_password_from_phone(phone: str) -> str:
    """Canonical staff password = 10-digit mobile PIN."""
    pin = terminal_pin(phone)
    if not pin:
        raise ValueError('A valid 10-digit mobile number is required for the login password.')
    return pin


def ensure_employee_login(employee, *, requested_by=None) -> User:
    """
    Create or return the linked User for an employee.

    Login: email (as used on the sign-in form).
    Password: 10-digit mobile number (owner hands credentials; no invite email).
    """
    if employee.user_id:
        return employee.user

    email = (employee.email or '').strip().lower()
    if not email or '@' not in email:
        raise ValueError('Staff email is required to create a login.')

    password = employee_password_from_phone(employee.phone)

    if User.objects.filter(email__iexact=email).exists():
        raise ValueError(f'An account with email {email} already exists.')

    # Prefer email as username so it matches how staff think about login.
    username = email
    if User.objects.filter(username__iexact=username).exists():
        base = email.split('@')[0].lower().replace('.', '_')[:40] or 'staff'
        username = base
        n = 1
        while User.objects.filter(username=username).exists():
            username = f'{base}{n}'
            n += 1

    with transaction.atomic():
        # Login starts off; the owner turns it on with Activate login on Team.
        user = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            is_staff=True,
            is_superuser=False,
            is_active=False,
            first_name=(employee.name or '').split(' ', 1)[0][:30],
        )
        try:
            from members.models import UserProfile
            profile, _ = UserProfile.objects.get_or_create(
                user=user,
                defaults={
                    'account_type': UserProfile.ACCOUNT_STAFF,
                    'credentials_configured': True,
                },
            )
            profile.account_type = UserProfile.ACCOUNT_STAFF
            profile.credentials_configured = True
            profile.save(update_fields=['account_type', 'credentials_configured'])
        except Exception:
            pass

        employee.user = user
        employee.save(update_fields=['user', 'updated_at'])

        try:
            from members.enhanced_permissions import assign_role_for_employee
            assign_role_for_employee(employee)
        except Exception:
            pass

        # Drop any pending invites — login is ready without email.
        try:
            from members.models import EmployeeInvite
            EmployeeInvite.objects.filter(
                employee=employee, status=EmployeeInvite.PENDING
            ).update(status=EmployeeInvite.EXPIRED)
        except Exception:
            pass

    return user


def employee_login_keeps_own_password(employee) -> bool:
    """Owner and developer logins keep the password they set. Staff use the mobile PIN."""
    user = getattr(employee, 'user', None)
    if user is None:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    try:
        from members.models import Employee
        if employee.has_job_role(Employee.JOB_GYM_OWNER):
            return True
    except Exception:
        pass
    try:
        from gym_manager.brand import is_developer_account
        return bool(is_developer_account(user))
    except Exception:
        return False


def sync_employee_user_credentials(employee) -> None:
    """Keep linked User email in sync after staff profile edits.

    Staff passwords stay equal to the 10-digit mobile. Owner and developer
    passwords are left unchanged.
    """
    if not employee.user_id:
        return
    user = employee.user
    email = (employee.email or '').strip().lower()
    update_fields = []
    if email and '@' in email and user.email.lower() != email:
        user.email = email
        update_fields.append('email')
    if not employee_login_keeps_own_password(employee):
        password = employee_password_from_phone(employee.phone)
        user.set_password(password)
        update_fields.append('password')
    if update_fields:
        user.save(update_fields=update_fields)
