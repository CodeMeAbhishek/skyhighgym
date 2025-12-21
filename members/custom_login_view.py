from django.contrib.auth import login, authenticate
from django.shortcuts import render, redirect
from django.urls import reverse
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.conf import settings
from django.core.mail import send_mail, EmailMessage, get_connection
from django.utils import timezone
import random
import logging
from .custom_login_form import CustomLoginForm
from .audit_utils import log_audit, log_activity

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

def custom_login_view(request):
    if request.user.is_authenticated:
        return redirect(reverse('members:member_list'))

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
        # OTP correct, log in user
        user_id = request.session.get('pending_superuser')
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.filter(id=user_id, is_superuser=True).first()
        if user:
            login(request, user)
            
            # Log the login
            log_audit(
                model_name='User',
                object_id=user.pk,
                action='LOGIN',
                after_data={
                    'username': user.username,
                    'is_superuser': user.is_superuser,
                    'is_staff': user.is_staff,
                    'login_type': 'superuser',
                },
                user=user,
                request=request,
                reason='Superuser login with OTP'
            )
            
            # Log activity
            log_activity(
                user=user,
                action='User Login',
                description=f'Superuser {user.username} logged in successfully',
                request=request
            )
            
            # Email notification is handled by signal handler in members/signals.py
            
            # Clean up session
            for key in ['pending_superuser', 'superuser_otp', 'superuser_otp_time']:
                if key in request.session:
                    del request.session[key]
            return redirect('landing_page')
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
        # OTP correct, log in user
        user_id = request.session.get('pending_staff')
        from django.contrib.auth import get_user_model
        User = get_user_model()
        user = User.objects.filter(id=user_id, is_staff=True, is_superuser=False).first()
        if user:
            login(request, user)
            
            # Log the login
            log_audit(
                model_name='User',
                object_id=user.pk,
                action='LOGIN',
                after_data={
                    'username': user.username,
                    'is_superuser': user.is_superuser,
                    'is_staff': user.is_staff,
                    'login_type': 'staff',
                },
                user=user,
                request=request,
                reason='Staff login with OTP'
            )
            
            # Log activity
            log_activity(
                user=user,
                action='User Login',
                description=f'Staff {user.username} logged in successfully',
                request=request
            )
            
            # Email notification is handled by signal handler in members/signals.py
            
            # Clean up session
            for key in ['pending_staff', 'staff_otp', 'staff_otp_time']:
                if key in request.session:
                    del request.session[key]
            return redirect('landing_page')
        else:
            messages.error(request, 'User not found. Please login again.')
            return redirect('custom_login')

    if request.method == 'POST':
        form = CustomLoginForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            password = form.cleaned_data['password']
            login_as = form.cleaned_data['login_as']
            user = authenticate(request, username=username, password=password)
            if user is not None:
                if login_as == 'superuser' and user.is_superuser:
                    # Generate OTP, send to the specific user's email, and show OTP form
                    otp = str(random.randint(100000, 999999))
                    request.session['pending_superuser'] = user.id
                    request.session['superuser_otp'] = otp
                    request.session['superuser_otp_time'] = timezone.now().isoformat()
                    
                    # Check if user has an email address
                    if not user.email:
                        messages.error(request, "Your account doesn't have an email address configured. Please contact support.")
                        request.session.pop('pending_superuser', None)
                        return redirect('custom_login')
                    
                    try:
                        # Send OTP to the specific user's email
                        subject = 'Your Superuser Login OTP'
                        body = f'Your OTP for superuser login is: {otp}'
                        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')

                        # Use an explicit connection with timeout and detailed logging
                        logging.info(
                            f"Attempting to send OTP email: host={getattr(settings, 'EMAIL_HOST', None)}, "
                            f"port={getattr(settings, 'EMAIL_PORT', None)}, tls={getattr(settings, 'EMAIL_USE_TLS', None)}, "
                            f"timeout={getattr(settings, 'EMAIL_TIMEOUT', None)}, user_set={(settings.EMAIL_HOST_USER != '')}"
                        )

                        connection = get_connection(
                            timeout=getattr(settings, 'EMAIL_TIMEOUT', 20)
                        )
                        email = EmailMessage(subject, body, from_email, [user.email], connection=connection)
                        sent_count = connection.send_messages([email])
                        logging.info(f"OTP email sent result (superuser): {sent_count}")
                        masked_email = mask_email(user.email)
                        messages.info(request, f'An OTP has been sent to your registered email ({masked_email}).')
                    except Exception as e:
                        # Log error without exposing details
                        logging.exception(f"Failed to send superuser OTP email to {user.email}: {e}")
                        messages.error(request, 'Failed to send OTP. Please contact support.')
                        request.session.pop('pending_superuser', None)
                        return redirect('custom_login')
                    return render(request, 'otp_login_form.html', {'login_type': 'superuser'})
                elif login_as == 'staff' and user.is_staff and not user.is_superuser:
                    # Generate OTP, send to the specific user's email, and show OTP form
                    otp = str(random.randint(100000, 999999))
                    request.session['pending_staff'] = user.id
                    request.session['staff_otp'] = otp
                    request.session['staff_otp_time'] = timezone.now().isoformat()
                    
                    # Check if user has an email address
                    if not user.email:
                        messages.error(request, "Your account doesn't have an email address configured. Please contact support.")
                        request.session.pop('pending_staff', None)
                        return redirect('custom_login')
                    
                    try:
                        # Send OTP to the specific user's email
                        subject = 'Your Staff Login OTP'
                        body = f'Your OTP for staff login is: {otp}'
                        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@example.com')

                        logging.info(
                            f"Attempting to send OTP email: host={getattr(settings, 'EMAIL_HOST', None)}, "
                            f"port={getattr(settings, 'EMAIL_PORT', None)}, tls={getattr(settings, 'EMAIL_USE_TLS', None)}, "
                            f"timeout={getattr(settings, 'EMAIL_TIMEOUT', None)}, user_set={(settings.EMAIL_HOST_USER != '')}"
                        )

                        connection = get_connection(
                            timeout=getattr(settings, 'EMAIL_TIMEOUT', 20)
                        )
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
                else:
                    messages.error(request, f"You do not have {login_as} permissions or your role is misconfigured.")
            else:
                messages.error(request, 'Invalid credentials.')
    else:
        form = CustomLoginForm()
    return render(request, 'login.html', {'form': form})
