from django.contrib.auth import login, authenticate
from django.shortcuts import render, redirect
from django.urls import reverse
from django.contrib import messages
import logging
from .custom_login_form import CustomLoginForm
from .audit_utils import log_audit, log_activity
from .account_setup import accounts_needing_setup
from gym_manager.brand import gym_branch, gym_name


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
    # Desk: once-per-day WhatsApp expiry + birthday (no Task Scheduler)
    try:
        from members.utils.whatsapp_jobs import maybe_run_whatsapp_daily
        maybe_run_whatsapp_daily()
    except Exception:
        pass
    return redirect('landing_page')


def custom_login_view(request):
    if request.user.is_authenticated:
        return redirect(reverse('members:member_list'))

    pending_setup = accounts_needing_setup()

    if request.method == 'POST':
        form = CustomLoginForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            user = authenticate(request, username=username, password=password)
            if user is not None:
                if not _credentials_ready(user):
                    messages.error(
                        request,
                        'This account still needs first-time setup. Use First-time Account Setup below.',
                    )
                    return redirect('first_time_setup')

                # Auto-detect role, log in directly — no OTP
                if user.is_superuser:
                    return _finish_login(request, user, 'superuser', 'Superuser login')
                elif user.is_staff:
                    return _finish_login(request, user, 'staff', 'Staff login')
                else:
                    messages.error(
                        request,
                        'Your account is not configured for access. Please contact your Gym Owner.',
                    )
            else:
                messages.error(request, 'Invalid username or password.')
    else:
        form = CustomLoginForm()

    return render(request, 'login.html', {
        'form': form,
        'pending_setup': pending_setup,
    })
