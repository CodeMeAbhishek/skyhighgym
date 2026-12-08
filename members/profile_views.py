"""
Authenticated user profile management.

Any profile change (username, email, name, password, Excel password) requires
OTP verification sent to the configured superuser OTP email (EXCEL_OTP_EMAIL / ADMIN_EMAIL),
regardless of which user is making the change.
"""

import logging
import random
import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from gym_manager.brand import excel_otp_emails, gym_name
from members.enhanced_permissions import has_model_permission
from members.email_verification_views import member_email_otp_enabled
from members.utils.email_helpers import get_admin_emails
from members.utils.env_store import upsert_env_value
from members.utils.mail import send_system_mail


def _can_manage_security(user):
    from members.utils.owner_export import can_manage_gym_settings

    return can_manage_gym_settings(user)


def _profile_context(user, **extra):
    from members.utils.owner_export import can_manage_gym_settings

    return {
        'form_username': extra.get('form_username', user.username),
        'form_email': extra.get('form_email', user.email or ''),
        'form_first_name': extra.get('form_first_name', user.first_name or ''),
        'form_last_name': extra.get('form_last_name', user.last_name or ''),
        'is_superuser': user.is_superuser,
        'excel_password_set': extra.get(
            'excel_password_set',
            bool(getattr(settings, 'EXCEL_PASSWORD', '') or ''),
        ),
        'can_manage_security': _can_manage_security(user),
        'can_change_password': can_manage_gym_settings(user),
        'member_email_otp_enabled': member_email_otp_enabled(),
    }


USERNAME_RE = re.compile(r'^[A-Za-z0-9_@.+\-]{3,150}$')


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


def _verification_emails():
    return excel_otp_emails() or get_admin_emails()


def _clear_profile_session(request):
    for key in (
        'profile_pending',
        'profile_otp',
        'profile_otp_time',
    ):
        request.session.pop(key, None)


@login_required
@require_http_methods(['GET', 'POST'])
def profile_view(request):
    user = request.user
    is_superuser = user.is_superuser
    current_excel = getattr(settings, 'EXCEL_PASSWORD', '') or ''

    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        email = (request.POST.get('email') or '').strip()
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()
        password = request.POST.get('password') or ''
        password_confirm = request.POST.get('password_confirm') or ''
        excel_password = request.POST.get('excel_password') if is_superuser else None
        excel_password_confirm = request.POST.get('excel_password_confirm') if is_superuser else None

        errors = []
        pending = {}

        if username and username != user.username:
            if not USERNAME_RE.match(username):
                errors.append('Username must be 3–150 characters and use letters, numbers, or @/./+/-/_.')
            elif username.startswith('__pending_'):
                errors.append('That username is reserved.')
            elif User.objects.filter(username__iexact=username).exclude(pk=user.pk).exists():
                errors.append('That username is already taken.')
            else:
                pending['username'] = username

        if email != (user.email or ''):
            if email and '@' not in email:
                errors.append('Enter a valid email address.')
            elif email and User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
                errors.append('That email is already used by another account.')
            else:
                pending['email'] = email

        if first_name != (user.first_name or ''):
            pending['first_name'] = first_name
        if last_name != (user.last_name or ''):
            pending['last_name'] = last_name

        if password or password_confirm:
            from members.utils.owner_export import can_manage_gym_settings

            if not can_manage_gym_settings(user):
                errors.append('Only gym owners can change passwords. Ask an owner if you need a reset.')
            elif password != password_confirm:
                errors.append('New password and confirmation do not match.')
            else:
                try:
                    validate_password(password, user=user)
                    pending['password'] = password
                except ValidationError as e:
                    errors.extend(list(e.messages))

        if is_superuser and (excel_password is not None) and excel_password != '':
            if excel_password != (excel_password_confirm or ''):
                errors.append('Excel password and confirmation do not match.')
            elif len(excel_password) < 4:
                errors.append('Excel password must be at least 4 characters.')
            elif excel_password != current_excel:
                pending['excel_password'] = excel_password

        if errors:
            for err in errors:
                messages.error(request, err)
            return render(request, 'profile.html', _profile_context(
                user,
                form_username=username,
                form_email=email,
                form_first_name=first_name,
                form_last_name=last_name,
                excel_password_set=bool(current_excel),
            ))

        if not pending:
            messages.info(request, 'No changes to save.')
            return redirect('user_profile')

        recipients = _verification_emails()
        if not recipients:
            messages.error(request, 'Admin OTP email is not configured. Cannot verify profile changes.')
            return redirect('user_profile')

        otp = str(random.randint(100000, 999999))
        request.session['profile_pending'] = pending
        request.session['profile_otp'] = otp
        request.session['profile_otp_time'] = timezone.now().isoformat()

        change_summary = ', '.join(sorted(pending.keys()))
        try:
            send_system_mail(
                subject=f'{gym_name()} — Profile change OTP ({user.username})',
                message=(
                    f'User "{user.username}" requested a profile update.\n\n'
                    f'Fields: {change_summary}\n\n'
                    f'OTP: {otp}\n'
                    f'This code expires in 5 minutes.\n'
                    f'If this was not expected, secure the account immediately.\n'
                ),
                recipient_list=recipients,
            )
            messages.info(
                request,
                f'An OTP was sent to the admin verification email ({_mask_email(recipients[0])}). '
                f'Enter it to apply your changes.',
            )
            return redirect('user_profile_verify')
        except Exception as e:
            logging.exception('Failed to send profile OTP: %s', e)
            _clear_profile_session(request)
            messages.error(request, 'Could not send verification OTP. Try again later.')
            return redirect('user_profile')

    return render(request, 'profile.html', _profile_context(
        user,
        excel_password_set=bool(current_excel),
    ))


@login_required
@require_http_methods(['GET', 'POST'])
def profile_verify_view(request):
    pending = request.session.get('profile_pending')
    session_otp = request.session.get('profile_otp')
    otp_time_str = request.session.get('profile_otp_time')

    if not pending or not session_otp or not otp_time_str:
        messages.error(request, 'No pending profile changes. Submit the profile form again.')
        return redirect('user_profile')

    if request.method == 'POST':
        entered = (request.POST.get('otp') or '').strip()
        try:
            otp_time = timezone.datetime.fromisoformat(otp_time_str)
        except Exception:
            _clear_profile_session(request)
            messages.error(request, 'Invalid OTP session. Please try again.')
            return redirect('user_profile')

        if timezone.now() - otp_time > timezone.timedelta(minutes=5):
            _clear_profile_session(request)
            messages.error(request, 'OTP expired. Please submit your changes again.')
            return redirect('user_profile')

        if entered != session_otp:
            messages.error(request, 'Invalid OTP. Please try again.')
            return render(request, 'profile_verify.html', {
                'pending_fields': sorted(pending.keys()),
                'masked_email': _mask_email((_verification_emails() or [''])[0]),
            })

        user = request.user
        from members.utils.owner_export import can_manage_gym_settings

        # Staff must never apply a password change even if one was smuggled into session.
        if 'password' in pending and not can_manage_gym_settings(user):
            pending.pop('password', None)
            messages.error(request, 'Only gym owners can change passwords. That change was skipped.')

        try:
            if 'username' in pending:
                user.username = pending['username']
            if 'email' in pending:
                user.email = pending['email']
            if 'first_name' in pending:
                user.first_name = pending['first_name']
            if 'last_name' in pending:
                user.last_name = pending['last_name']
            if 'password' in pending:
                user.set_password(pending['password'])
            user.save()

            if 'password' in pending:
                update_session_auth_hash(request, user)

            excel_skipped_render = False
            if 'excel_password' in pending and user.is_superuser:
                if getattr(settings, 'IS_ON_RENDER', False):
                    excel_skipped_render = True
                    pending.pop('excel_password', None)
                else:
                    upsert_env_value('EXCEL_PASSWORD', pending['excel_password'])

            _clear_profile_session(request)
            if excel_skipped_render:
                messages.warning(
                    request,
                    'Excel password was not saved on the web app. Set EXCEL_PASSWORD in the '
                    'Render dashboard environment variables, then redeploy.',
                )
            messages.success(request, 'Profile updated successfully.')
            return redirect('user_profile')
        except Exception as e:
            logging.exception('Failed applying profile changes: %s', e)
            from members.utils.client_messages import client_safe_error
            messages.error(request, client_safe_error(e, action='apply these changes'))
            return redirect('user_profile')

    return render(request, 'profile_verify.html', {
        'pending_fields': sorted(pending.keys()),
        'masked_email': _mask_email((_verification_emails() or [''])[0]),
    })
