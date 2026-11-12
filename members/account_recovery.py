"""
Forgot username / forgot password recovery for Admin and Staff accounts.

- Forgot username: email registered address with username (system SMTP)
- Forgot password: OTP to the account email, then set a new password
"""

import logging
import random

from django.contrib import messages
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from gym_manager.brand import gym_name
from members.utils.mail import send_system_mail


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


def _find_recoverable_user(*, username=None, email=None):
    qs = User.objects.filter(is_active=True).filter(Q(is_superuser=True) | Q(is_staff=True))
    user = None
    if username:
        user = qs.filter(username__iexact=username.strip()).first()
    elif email:
        user = qs.filter(email__iexact=email.strip()).first()
    if not user:
        return None
    try:
        profile = user.profile
        if profile.account_type in (profile.ACCOUNT_ADMIN, profile.ACCOUNT_STAFF):
            if not profile.credentials_configured:
                return None
    except Exception:
        pass
    if not user.has_usable_password():
        return None
    return user


def _clear_reset_session(request):
    for key in (
        'pwd_reset_user_id',
        'pwd_reset_otp',
        'pwd_reset_otp_time',
        'pwd_reset_verified',
    ):
        request.session.pop(key, None)


@require_http_methods(['GET', 'POST'])
def forgot_account_view(request):
    """Choose forgot username or forgot password and start the flow."""
    if request.user.is_authenticated:
        return redirect('members:dashboard')

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'forgot_username':
            email = (request.POST.get('email') or '').strip()
            if not email or '@' not in email:
                messages.error(request, 'Enter the email address registered on your account.')
                return redirect('forgot_account')

            user = _find_recoverable_user(email=email)
            if user and user.email:
                try:
                    send_system_mail(
                        subject=f'{gym_name()} — Your username',
                        message=(
                            f'Hello,\n\n'
                            f'A username reminder was requested for {gym_name()}.\n\n'
                            f'Your username is: {user.username}\n\n'
                            f'If you did not request this, you can ignore this email.\n'
                        ),
                        recipient_list=[user.email],
                    )
                except Exception as e:
                    logging.exception('Failed to send username reminder: %s', e)
                    messages.error(request, 'Could not send email. Please try again later or contact support.')
                    return redirect('forgot_account')

            messages.success(
                request,
                f'If an account exists for {_mask_email(email)}, the username was sent to that address.',
            )
            return redirect('custom_login')

        if action == 'forgot_password':
            identifier = (request.POST.get('identifier') or '').strip()
            if not identifier:
                messages.error(request, 'Enter your username or registered email.')
                return redirect('forgot_account')

            if '@' in identifier:
                user = _find_recoverable_user(email=identifier)
            else:
                user = _find_recoverable_user(username=identifier)

            if not user or not user.email:
                messages.success(
                    request,
                    'If that account exists, an OTP was sent to the registered email.',
                )
                return redirect('custom_login')

            otp = str(random.randint(100000, 999999))
            request.session['pwd_reset_user_id'] = user.id
            request.session['pwd_reset_otp'] = otp
            request.session['pwd_reset_otp_time'] = timezone.now().isoformat()
            request.session['pwd_reset_verified'] = False

            try:
                send_system_mail(
                    subject=f'{gym_name()} — Password reset OTP',
                    message=(
                        f'Your OTP to reset the password for username "{user.username}" is: {otp}\n\n'
                        f'This code expires in 5 minutes.\n'
                        f'If you did not request a reset, ignore this email.\n'
                    ),
                    recipient_list=[user.email],
                )
                messages.info(
                    request,
                    f'An OTP was sent to {_mask_email(user.email)}. Enter it to continue.',
                )
                return redirect('forgot_password_otp')
            except Exception as e:
                logging.exception('Failed to send password reset OTP: %s', e)
                _clear_reset_session(request)
                messages.error(request, 'Could not send OTP. Please try again later.')
                return redirect('forgot_account')

        messages.error(request, 'Invalid recovery action.')
        return redirect('forgot_account')

    return render(request, 'forgot_account.html')


@require_http_methods(['GET', 'POST'])
def forgot_password_otp_view(request):
    if request.user.is_authenticated:
        return redirect('members:dashboard')

    user_id = request.session.get('pwd_reset_user_id')
    session_otp = request.session.get('pwd_reset_otp')
    otp_time_str = request.session.get('pwd_reset_otp_time')
    if not user_id or not session_otp or not otp_time_str:
        messages.error(request, 'Password reset session expired. Please start again.')
        return redirect('forgot_account')

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if not user:
        _clear_reset_session(request)
        messages.error(request, 'Account not found. Please start again.')
        return redirect('forgot_account')

    if request.method == 'POST':
        entered = (request.POST.get('otp') or '').strip()
        try:
            otp_time = timezone.datetime.fromisoformat(otp_time_str)
        except Exception:
            _clear_reset_session(request)
            messages.error(request, 'Invalid OTP session. Please start again.')
            return redirect('forgot_account')

        if timezone.now() - otp_time > timezone.timedelta(minutes=5):
            _clear_reset_session(request)
            messages.error(request, 'OTP expired. Please start again.')
            return redirect('forgot_account')

        if entered != session_otp:
            messages.error(request, 'Invalid OTP. Please try again.')
            return render(request, 'forgot_password_otp.html', {
                'masked_email': _mask_email(user.email),
            })

        request.session['pwd_reset_verified'] = True
        messages.success(request, 'OTP verified. Choose a new password.')
        return redirect('forgot_password_reset')

    return render(request, 'forgot_password_otp.html', {
        'masked_email': _mask_email(user.email),
    })


@require_http_methods(['GET', 'POST'])
def forgot_password_reset_view(request):
    if request.user.is_authenticated:
        return redirect('members:dashboard')

    if not request.session.get('pwd_reset_verified'):
        messages.error(request, 'Verify OTP before setting a new password.')
        return redirect('forgot_account')

    user_id = request.session.get('pwd_reset_user_id')
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if not user:
        _clear_reset_session(request)
        messages.error(request, 'Account not found. Please start again.')
        return redirect('forgot_account')

    if request.method == 'POST':
        password = request.POST.get('password') or ''
        password_confirm = request.POST.get('password_confirm') or ''
        errors = []
        if password != password_confirm:
            errors.append('Password and confirmation do not match.')
        else:
            try:
                validate_password(password, user=user)
            except ValidationError as e:
                errors.extend(list(e.messages))

        if errors:
            for err in errors:
                messages.error(request, err)
            return render(request, 'forgot_password_reset.html', {'username': user.username})

        user.set_password(password)
        user.save()
        _clear_reset_session(request)
        messages.success(request, 'Password updated. You can log in with your new password.')
        return redirect('custom_login')

    return render(request, 'forgot_password_reset.html', {'username': user.username})
