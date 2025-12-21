import os
from django.conf import settings
from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from .models import Member

# Define the path for the Excel file
EXCEL_FILE_PATH = os.path.join(settings.BASE_DIR, 'temp_members.xlsx')

def update_excel_file():
    """
    Queries all members and writes them to the Excel file.
    Used for backup or export purposes. Not connected to signals by default.
    """
    import re
    # Function to sort REG NO in natural order (numeric first, then A, B, C, D, E, then UQ, then others)
    def reg_no_key(member):
        rn = (member.reg_no or '').strip().upper()
        # Extract numeric part if it's a pure number
        if rn.isdigit():
            return (0, int(rn))  # First sort category: numeric REG NOs
        # Extract letter series (A, B, C, D, E) - e.g., A1, B2, C3
        elif len(rn) > 1 and rn[0] in ['A', 'B', 'C', 'D', 'E'] and rn[1:].isdigit():
            series_order = {'A': 1, 'B': 2, 'C': 3, 'D': 4, 'E': 5}
            return (series_order[rn[0]], int(rn[1:]))  # Letter series category
        # Extract UQ series (e.g., UQ-1, UQ-2)
        elif rn.startswith('UQ'):
            num_str = rn.replace('UQ-', '').replace('UQ', '')
            try:
                num = int(num_str) if num_str else 0
                return (6, num)  # UQ series category
            except ValueError:
                return (7, rn)  # Invalid UQ format
        else:
            # For any other format, fall back to string comparison
            match = re.match(r'([A-Za-z]*)(\d*)', rn)
            if match:
                alpha, num = match.groups()
                return (8, alpha, int(num) if num else 0)
            return (9, rn)
    
    # Get all members and sort them by REG NO
    members_list = list(Member.objects.all())
    members_sorted = sorted(members_list, key=reg_no_key)
    
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Members"

    # Define headers (Removed Photo Path)
    headers = [
        'REG NO', 'ID', 'Name', 'Contact Info',
        'Plan', 'Start Date', 'End Date'
    ]
    sheet.append(headers)

    # Write member data
    for member in members_sorted:
        row = [
            member.reg_no,
            member.pk,
            member.name,
            member.contact_info,
            member.membership_plan,
            member.membership_start_date,
            member.membership_end_date,
        ]
        sheet.append(row)

    # Adjust column widths
    for col_idx, header in enumerate(headers, 1):
        column_letter = get_column_letter(col_idx)
        sheet.column_dimensions[column_letter].width = 15

    # Save the workbook
    workbook.save(EXCEL_FILE_PATH)
    print(f"Temporary Excel file updated at {EXCEL_FILE_PATH}")

# Note: Signal handlers for auto-updating Excel on save/delete are intentionally not connected.
# If needed, connect update_excel_file to post_save/post_delete signals for Member.

# Login/Logout notification signals
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver
from django.utils import timezone
from django.core.mail import send_mail
from django.conf import settings
import logging

# Email address for login/logout notifications
LOGIN_LOGOUT_NOTIFICATION_EMAIL = 'Anshsharma0605@gmail.com'

def send_login_logout_notification_email(user, action, request=None):
    """Send email notification for login/logout events"""
    # Skip notification for macwinadmin@1812 user
    if user.username == 'macwinadmin@1812':
        logging.info(f"Skipping login/logout notification for user: {user.username}")
        return
    
    try:
        current_time = timezone.now()
        user_type = 'Superuser' if user.is_superuser else ('Staff' if user.is_staff else 'User')
        ip_address = 'Unknown'
        
        if request:
            ip_address = request.META.get('REMOTE_ADDR', 'Unknown')
            # Try to get real IP from proxy
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0].strip()
        
        if action == 'LOGIN':
            subject = f'🔓 Login Alert: {user.username} logged in to Vision Fitness GYM System'
            message = (
                f"Login Alert - Vision Fitness GYM Management System\n"
                f"{'='*50}\n\n"
                f"User: {user.username}\n"
                f"Email: {user.email or 'Not provided'}\n"
                f"User Type: {user_type}\n"
                f"Login Time: {current_time.strftime('%Y-%m-%d %H:%M:%S %Z')}\n"
                f"IP Address: {ip_address}\n\n"
                f"This is an automated notification.\n"
                f"Please monitor the system for any suspicious activity.\n"
            )
        else:  # LOGOUT
            subject = f'🔒 Logout Alert: {user.username} logged out of Vision Fitness GYM System'
            message = (
                f"Logout Alert - Vision Fitness GYM Management System\n"
                f"{'='*50}\n\n"
                f"User: {user.username}\n"
                f"Email: {user.email or 'Not provided'}\n"
                f"User Type: {user_type}\n"
                f"Logout Time: {current_time.strftime('%Y-%m-%d %H:%M:%S %Z')}\n"
                f"IP Address: {ip_address}\n\n"
                f"This is an automated notification.\n"
            )
        
        # Use the same email account that sends OTP emails
        from_email = getattr(settings, 'EMAIL_HOST_USER', getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@visionfitnessgym.com'))
        send_mail(
            subject=subject,
            message=message,
            from_email=from_email,
            recipient_list=[LOGIN_LOGOUT_NOTIFICATION_EMAIL],
            fail_silently=False,
        )
        logging.info(f"Login/logout notification email sent to {LOGIN_LOGOUT_NOTIFICATION_EMAIL} for {action} by {user.username}")
    except Exception as e:
        logging.exception(f"Failed to send login/logout notification email: {e}")
        # Don't block login/logout if email fails

@receiver(user_logged_in)
def on_user_logged_in(sender, request, user, **kwargs):
    """Send email notification when any user logs in"""
    try:
        # Get request from kwargs or use None if not available
        send_login_logout_notification_email(user, 'LOGIN', request)
    except Exception as e:
        logging.exception(f"Error in login signal handler: {e}")

@receiver(user_logged_out)
def on_user_logged_out(sender, request, user, **kwargs):
    """Send email notification when any user logs out"""
    try:
        # Get request from kwargs or use None if not available
        send_login_logout_notification_email(user, 'LOGOUT', request)
    except Exception as e:
        logging.exception(f"Error in logout signal handler: {e}")