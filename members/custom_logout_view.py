from django.contrib.auth import logout
from django.shortcuts import redirect
from django.contrib import messages
from django.urls import reverse
from .audit_utils import log_audit, log_activity

def custom_logout_view(request):
    """Custom logout view with audit tracking"""
    if request.user.is_authenticated:
        # Log the logout
        log_audit(
            model_name='User',
            object_id=request.user.pk,
            action='LOGOUT',
            after_data={
                'username': request.user.username,
                'is_superuser': request.user.is_superuser,
                'is_staff': request.user.is_staff,
            },
            user=request.user,
            request=request,
            reason='User logout'
        )
        
        # Log activity
        log_activity(
            user=request.user,
            action='User Logout',
            description=f'User {request.user.username} logged out',
            request=request
        )
        
        # Email notification is handled by signal handler in members/signals.py
        
        # Logout the user
        logout(request)
        messages.success(request, 'You have been logged out successfully.')
    
    return redirect('custom_login')
