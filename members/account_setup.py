"""
First-time account setup for Admin and Staff.

Flow:
1. Choose account type (admin/staff) that still needs setup
2. Verify ownership via OTP sent to the env-configured email
3. Choose username + password (with confirmation); stored with Django password hashing
"""

import logging
import random
import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from members.models import UserProfile
from members.utils.mail import get_system_connection, system_from_email
from gym_manager.brand import gym_name


USERNAME_RE = re.compile(r'^[A-Za-z0-9_@.+\-]{3,150}$')


def _pending_profiles():
    return (
        UserProfile.objects
        .filter(
            account_type__in=[UserProfile.ACCOUNT_ADMIN, UserProfile.ACCOUNT_STAFF],
            credentials_configured=False,
        )
        .select_related('user')
        .order_by('account_type')
    )


def accounts_needing_setup():
    return list(_pending_profiles())


def _mask_email(email):
    if not email or '@' not in email:
        return email or ''
    local, domain = email.split('@', 1)
    masked_local = (local[0] + '*' * max(len(local) - 1, 1)) if local else '*'
    if '.' in domain:
        name, _, tld = domain.rpartition('.')
        masked_domain = (name[0] + '*' * max(len(name) - 1, 1) if name else '*') + '.' + tld
    else:
        masked_domain = domain[0] + '*' * max(len(domain) - 1, 1)
    return f'{masked_local}@{masked_domain}'


def _clear_setup_session(request):
    for key in (
        'setup_account_type',
        'setup_user_id',
        'setup_otp',
        'setup_otp_time',
        'setup_otp_verified',
    ):
        request.session.pop(key, None)


@require_http_methods(['GET', 'POST'])
def first_time_setup_view(request):
    """Entry point: list pending accounts and start OTP for one of them."""
    if request.user.is_authenticated:
        return redirect('members:dashboard')

    pending = accounts_needing_setup()
    if not pending:
        messages.info(request, 'All client accounts are already configured. Please log in.')
        return redirect('custom_login')

    if request.method == 'POST':
        account_type = (request.POST.get('account_type') or '').strip().lower()
        profile = next((p for p in pending if p.account_type == account_type), None)
        if not profile:
            messages.error(request, 'Invalid account selection.')
            return redirect('first_time_setup')

        if not profile.user.email:
            messages.error(request, 'This account has no email configured. Update ADMIN_EMAIL / STAFF_EMAIL in .env and re-run setup_users.')
            return redirect('first_time_setup')

        otp = str(random.randint(100000, 999999))
        request.session['setup_account_type'] = profile.account_type
        request.session['setup_user_id'] = profile.user_id
        request.session['setup_otp'] = otp
        request.session['setup_otp_time'] = timezone.now().isoformat()
        request.session['setup_otp_verified'] = False

        try:
            subject = f'{gym_name()} — First-time account setup OTP'
            body = (
                f'Your OTP to set up the {profile.get_account_type_display()} account is: {otp}\n\n'
                f'This code expires in 5 minutes.\n'
                f'If you did not request this, ignore this email.'
            )
            from_email = system_from_email()
            connection = get_system_connection(timeout=getattr(settings, 'EMAIL_TIMEOUT', 20))
            email = EmailMessage(subject, body, from_email, [profile.user.email], connection=connection)
            connection.send_messages([email])
            messages.info(
                request,
                f'An OTP was sent to {_mask_email(profile.user.email)}. Enter it to continue.',
            )
            return redirect('first_time_setup_otp')
        except Exception as e:
            logging.exception('Failed to send first-time setup OTP: %s', e)
            _clear_setup_session(request)
            messages.error(request, 'Failed to send OTP. Check SMTP settings in .env and try again.')
            return redirect('first_time_setup')

    return render(request, 'account_setup_start.html', {
        'pending_accounts': pending,
        'gym_name': gym_name(),
    })


@require_http_methods(['GET', 'POST'])
def first_time_setup_otp_view(request):
    user_id = request.session.get('setup_user_id')
    session_otp = request.session.get('setup_otp')
    otp_time_str = request.session.get('setup_otp_time')
    if not user_id or not session_otp or not otp_time_str:
        messages.error(request, 'Setup session expired. Please start again.')
        _clear_setup_session(request)
        return redirect('first_time_setup')

    profile = (
        UserProfile.objects
        .filter(user_id=user_id, credentials_configured=False)
        .select_related('user')
        .first()
    )
    if not profile:
        messages.error(request, 'Account no longer needs setup.')
        _clear_setup_session(request)
        return redirect('custom_login')

    if request.method == 'POST':
        entered = (request.POST.get('otp') or '').strip()
        try:
            otp_time = timezone.datetime.fromisoformat(otp_time_str)
        except Exception:
            messages.error(request, 'Invalid OTP session. Please start again.')
            _clear_setup_session(request)
            return redirect('first_time_setup')

        if timezone.now() - otp_time > timezone.timedelta(minutes=5):
            messages.error(request, 'OTP expired. Please start again.')
            _clear_setup_session(request)
            return redirect('first_time_setup')

        if entered != session_otp:
            messages.error(request, 'Invalid OTP. Please try again.')
            return render(request, 'account_setup_otp.html', {
                'account_type_label': profile.get_account_type_display(),
                'masked_email': _mask_email(profile.user.email),
            })

        request.session['setup_otp_verified'] = True
        messages.success(request, 'OTP verified. Choose your username and password.')
        return redirect('first_time_setup_credentials')

    return render(request, 'account_setup_otp.html', {
        'account_type_label': profile.get_account_type_display(),
        'masked_email': _mask_email(profile.user.email),
    })


@require_http_methods(['GET', 'POST'])
def first_time_setup_credentials_view(request):
    if not request.session.get('setup_otp_verified'):
        messages.error(request, 'Verify OTP before setting credentials.')
        return redirect('first_time_setup')

    user_id = request.session.get('setup_user_id')
    profile = (
        UserProfile.objects
        .filter(user_id=user_id, credentials_configured=False)
        .select_related('user')
        .first()
    )
    if not profile:
        messages.error(request, 'Account no longer needs setup.')
        _clear_setup_session(request)
        return redirect('custom_login')

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''
        password_confirm = request.POST.get('password_confirm') or ''
        errors = []

        if not USERNAME_RE.match(username):
            errors.append('Username must be 3–150 characters and use letters, numbers, or @/./+/-/_.')
        elif username.startswith('__pending_'):
            errors.append('That username is reserved. Please choose another.')
        elif User.objects.filter(username__iexact=username).exclude(pk=profile.user_id).exists():
            errors.append('That username is already taken.')

        if password != password_confirm:
            errors.append('Password and confirmation do not match.')
        else:
            try:
                validate_password(password, user=profile.user)
            except ValidationError as e:
                errors.extend(list(e.messages))

        if errors:
            for err in errors:
                messages.error(request, err)
            return render(request, 'account_setup_credentials.html', {
                'account_type_label': profile.get_account_type_display(),
                'username': username,
            })

        user = profile.user
        user.username = username
        user.set_password(password)
        user.save()
        profile.credentials_configured = True
        profile.save(update_fields=['credentials_configured', 'updated_at'])

        _clear_setup_session(request)
        messages.success(
            request,
            f'{profile.get_account_type_display()} account configured. You can log in with your new username.',
        )
        return redirect('custom_login')

    return render(request, 'account_setup_credentials.html', {
        'account_type_label': profile.get_account_type_display(),
        'username': '',
    })
