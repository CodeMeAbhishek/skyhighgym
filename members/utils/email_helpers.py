"""
Email helper functions for the gym management application.
Recipient lists are driven by environment / settings — no hardcoded client emails.
"""

from django.contrib.auth.models import User

from gym_manager.brand import admin_emails, backup_emails, excel_otp_emails


def get_admin_emails():
    """
    Prefer env ADMIN_EMAIL; fall back to superuser emails in the database.
    """
    configured = admin_emails()
    if configured:
        return configured
    admin_users = User.objects.filter(is_superuser=True)
    return [user.email for user in admin_users.distinct() if user.email]


def get_otp_emails():
    """Emails that should receive Excel / sensitive OTPs."""
    configured = excel_otp_emails()
    return configured or get_admin_emails()


def get_backup_emails():
    """Emails that should receive database / Excel cloud backups."""
    configured = backup_emails()
    return configured or get_admin_emails()


def get_logged_in_user_email(request):
    if request and request.user and request.user.is_authenticated:
        return request.user.email
    return None
