from django.contrib.auth import login, authenticate
from django.shortcuts import render, redirect
from django.urls import reverse
from django.contrib import messages
from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone
import random
import logging
from .custom_login_form import CustomLoginForm
from .audit_utils import log_audit, log_activity
from .account_setup import accounts_needing_setup
from gym_manager.brand import gym_name
from members.utils.mail import get_system_connection, system_from_email


def mask_email(email):
    """Mask email address for privacy (e.g., user@example.com -> u***@e***.com)"""
    if not email or '@' not in email:
        return email
    local, domain = email.split('@', 1)
    if len(local) > 2:
        masked_local = local[0] + '*' * (len(local) - 1)
    else:
        masked_local = '*' * len(local)

    if '.' in domain:
        domain_parts = domain.split('.')
        if len(domain_parts) >= 2:
            masked_domain = domain_parts[0][0] + '*' * (len(domain_parts[0]) - 1) + '.' + domain_parts[-1]
        else:
            masked_domain = domain[0] + '*' * (len(domain) - 1)
    else:
        masked_domain = domain[0] + '*' * (len(domain) - 1)

    return masked_local + '@' + masked_domain


def _credentials_ready(user):
    try:
        profile = user.profile
    except Exception:
        return True
    if profile.account_type == profile.ACCOUNT_DEVELOPER:
        return True
    return bool(profile.credentials_configured)


def _finish_login(request, user, login_type, reason):
    login(request, user)
    log_audit(
        model_name='User',
        object_id=user.pk,
        action='LOGIN',
        after_data={
            'username': user.username,
            'is_superuser': user.is_superuser,
            'is_staff': user.is_staff,
            'login_type': login_type,
        },
        user=user,
        request=request,
        reason=reason,
    )
    log_activity(
        user=user,
        action='User Login',
        description=f'{login_type.capitalize()} {user.username} logged in successfully',
        request=request,
    )
    return redirect('landing_page')


def custom_login_view(request):
    if request.user.is_authenticated:
        return redirect(reverse('members:member_list'))

    pending_setup = accounts_needing_setup()

    # OTP verification step for superuser
    if request.method == 'POST' and request.session.get('pending_superuser'):
        entered_otp = request.POST.get('otp')
        session_otp = request.session.get('superuser_otp')
        otp_time_str = request.session.get('superuser_otp_time')
        if not session_otp or not otp_time_str:
            messages.error(request, 'OTP not found or session expired. Please login again.')
            request.session.pop('pending_superuser', None)
            return redirect('custom_login')
        try:
            otp_time = timezone.datetime.fromisoformat(otp_time_str)
        except Exception:
            messages.error(request, 'Invalid OTP timestamp. Please login again.')
            request.session.pop('pending_superuser', None)
            return redirect('custom_login')
        if timezone.now() - otp_time > timezone.timedelta(minutes=5):
            messages.error(request, 'OTP expired. Please login again.')
            request.session.pop('pending_superuser', None)
            return redirect('custom_login')
        if entered_otp != session_otp:
            messages.error(request, 'Invalid OTP. Please try again.')
            return render(request, 'otp_login_form.html', {'login_type': 'superuser'})
        user_id = request.session.get('pending_superuser')
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.filter(id=user_id, is_superuser=True).first()
        if user:
            for key in ['pending_superuser', 'superuser_otp', 'superuser_otp_time']:
                if key in request.session:
                    del request.session[key]
            return _finish_login(request, user, 'superuser', 'Superuser login with OTP')
        else:
            messages.error(request, 'User not found. Please login again.')
            return redirect('custom_login')

    # OTP verification step for staff
    if request.method == 'POST' and request.session.get('pending_staff'):
        entered_otp = request.POST.get('otp')
        session_otp = request.session.get('staff_otp')
        otp_time_str = request.session.get('staff_otp_time')
        if not session_otp or not otp_time_str:
            messages.error(request, 'OTP not found or session expired. Please login again.')
            request.session.pop('pending_staff', None)
            return redirect('custom_login')
        try:
            otp_time = timezone.datetime.fromisoformat(otp_time_str)
        except Exception:
            messages.error(request, 'Invalid OTP timestamp. Please login again.')
            request.session.pop('pending_staff', None)
            return redirect('custom_login')
        if timezone.now() - otp_time > timezone.timedelta(minutes=5):
            messages.error(request, 'OTP expired. Please login again.')
            request.session.pop('pending_staff', None)
            return redirect('custom_login')
        if entered_otp != session_otp:
            messages.error(request, 'Invalid OTP. Please try again.')
            return render(request, 'otp_login_form.html', {'login_type': 'staff'})
        user_id = request.session.get('pending_staff')
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.filter(id=user_id, is_staff=True, is_superuser=False).first()
        if user:
            for key in ['pending_staff', 'staff_otp', 'staff_otp_time']:
                if key in request.session:
                    del request.session[key]
            return _finish_login(request, user, 'staff', 'Staff login with OTP')
        else:
            messages.error(request, 'User not found. Please login again.')
            return redirect('custom_login')

    otp_via_email = getattr(settings, 'LOGIN_OTP_VIA_EMAIL', True)

    if request.method == 'POST':
        form = CustomLoginForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            login_as = form.cleaned_data['login_as']
            user = authenticate(request, username=username, password=password)
            if user is not None:
                if not _credentials_ready(user):
                    messages.error(
                        request,
                        'This account still needs first-time setup. Use First-time Account Setup below.',
                    )
                    return redirect('first_time_setup')
                if login_as == 'superuser' and user.is_superuser:
                    if not otp_via_email:
                        logging.warning(
                            'LOGIN_OTP_VIA_EMAIL=False — completing superuser login without email OTP '
                            '(typical on Render Free without Brevo/Resend).'
                        )
                        return _finish_login(
                            request, user, 'superuser',
                            'Superuser login without OTP (email OTP unavailable)',
                        )
                    otp = str(random.randint(100000, 999999))
                    request.session['pending_superuser'] = user.id
                    request.session['superuser_otp'] = otp
                    request.session['superuser_otp_time'] = timezone.now().isoformat()

                    if not user.email:
                        messages.error(request, "Your account doesn't have an email address configured. Please contact support.")
                        request.session.pop('pending_superuser', None)
                        return redirect('custom_login')

                    try:
                        subject = f'Your Superuser Login OTP — {gym_name()}'
                        body = f'Your OTP for superuser login is: {otp}'
                        from_email = system_from_email()
                        logging.info(
                            f"Attempting to send OTP email: backend={getattr(settings, 'EMAIL_BACKEND', None)}, "
                            f"host={getattr(settings, 'EMAIL_HOST', None)}, "
                            f"timeout={getattr(settings, 'EMAIL_TIMEOUT', None)}"
                        )
                        connection = get_system_connection(timeout=getattr(settings, 'EMAIL_TIMEOUT', 20))
                        email = EmailMessage(subject, body, from_email, [user.email], connection=connection)
                        sent_count = connection.send_messages([email])
                        logging.info(f"OTP email sent result (superuser): {sent_count}")
                        masked_email = mask_email(user.email)
                        messages.info(request, f'An OTP has been sent to your registered email ({masked_email}).')
                    except Exception as e:
                        logging.exception(f"Failed to send superuser OTP email to {user.email}: {e}")
                        messages.error(request, 'Failed to send OTP. Please contact support.')
                        request.session.pop('pending_superuser', None)
                        return redirect('custom_login')
                    return render(request, 'otp_login_form.html', {'login_type': 'superuser'})
                elif login_as == 'staff' and user.is_staff and not user.is_superuser:
                    if not otp_via_email:
                        logging.warning(
                            'LOGIN_OTP_VIA_EMAIL=False — completing staff login without email OTP '
                            '(typical on Render Free without Brevo/Resend).'
                        )
                        return _finish_login(
                            request, user, 'staff',
                            'Staff login without OTP (email OTP unavailable)',
                        )
                    otp = str(random.randint(100000, 999999))
                    request.session['pending_staff'] = user.id
                    request.session['staff_otp'] = otp
                    request.session['staff_otp_time'] = timezone.now().isoformat()

                    if not user.email:
                        messages.error(request, "Your account doesn't have an email address configured. Please contact support.")
                        request.session.pop('pending_staff', None)
                        return redirect('custom_login')

                    try:
                        subject = f'Your Staff Login OTP — {gym_name()}'
                        body = f'Your OTP for staff login is: {otp}'
                        from_email = system_from_email()
                        logging.info(
                            f"Attempting to send OTP email: backend={getattr(settings, 'EMAIL_BACKEND', None)}, "
                            f"host={getattr(settings, 'EMAIL_HOST', None)}, "
                            f"timeout={getattr(settings, 'EMAIL_TIMEOUT', None)}"
                        )
                        connection = get_system_connection(timeout=getattr(settings, 'EMAIL_TIMEOUT', 20))
                        email = EmailMessage(subject, body, from_email, [user.email], connection=connection)
                        sent_count = connection.send_messages([email])
                        logging.info(f"OTP email sent result (staff): {sent_count}")
                        masked_email = mask_email(user.email)
                        messages.info(request, f'An OTP has been sent to your registered email ({masked_email}).')
                    except Exception as e:
                        logging.exception(f"Failed to send staff OTP email to {user.email}: {e}")
                        messages.error(request, 'Failed to send OTP. Please contact support.')
                        request.session.pop('pending_staff', None)
                        return redirect('custom_login')
                    return render(request, 'otp_login_form.html', {'login_type': 'staff'})
                elif login_as == 'staff' and user.is_superuser:
                    messages.error(
                        request,
                        'This account is a Superuser. Choose Login as Superuser (not Staff).',
                    )
                else:
                    messages.error(request, f"You do not have {login_as} permissions or your role is misconfigured.")
            else:
                messages.error(request, 'Invalid credentials.')
    else:
        form = CustomLoginForm()
    return render(request, 'login.html', {
        'form': form,
        'pending_setup': pending_setup,
    })
