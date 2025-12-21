"""
Email helper functions for Vision Fitness GYM application.
Provides utilities for retrieving admin emails from database.
"""

from django.contrib.auth.models import User


def get_admin_emails():
    """
    Get all admin email addresses from the database.
    Returns emails of superusers only (excludes staff-only accounts).
    
    Returns:
        list: List of email addresses
    """
    admin_users = User.objects.filter(is_superuser=True)
    emails = [user.email for user in admin_users.distinct() if user.email]
    return emails


def get_otp_emails():
    """
    Get email addresses that should receive OTP codes.
    Returns superuser emails only (excludes staff-only accounts).
    
    Returns:
        list: List of email addresses for OTP delivery
    """
    return get_admin_emails()


def get_backup_emails():
    """
    Get email addresses that should receive database backups.
    Returns specific configured email addresses.
    
    Returns:
        list: List of email addresses for backup delivery
    """
    return ['visionfitness0605@gmail.com', 'Anshsharma0605@gmail.com']


def get_logged_in_user_email(request):
    """
    Get the email address of the currently logged-in user.
    
    Args:
        request: Django HttpRequest object
        
    Returns:
        str: Email address of logged-in user, or None if not logged in
    """
    if request and request.user and request.user.is_authenticated:
        return request.user.email
    return None
