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
import logging

from gym_manager.brand import (
    gym_name,
    login_notify_emails,
    should_skip_login_notification,
)
from members.utils.mail import send_system_mail


def send_login_logout_notification_email(user, action, request=None):
    """Send email notification for login/logout events via system/developer SMTP."""
    if should_skip_login_notification(user):
        logging.info(f"Skipping login/logout notification for user: {getattr(user, 'username', None)}")
        return

    recipients = login_notify_emails()
    if not recipients:
        logging.warning('LOGIN_NOTIFY_EMAIL / ADMIN_EMAIL not configured; skipping login alert')
        return

    try:
        # Display in configured local timezone (Asia/Kolkata), not UTC
        current_time = timezone.localtime(timezone.now())
        time_label = current_time.strftime('%d-%m-%Y %H:%M:%S')
        tz_name = current_time.tzname() or str(timezone.get_current_timezone())
        user_type = 'Superuser' if user.is_superuser else ('Staff' if user.is_staff else 'User')
        ip_address = 'Unknown'
        brand = gym_name()

        if request:
            ip_address = request.META.get('REMOTE_ADDR', 'Unknown')
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0].strip()

        if action == 'LOGIN':
            subject = f'Login Alert: {user.username} logged in to {brand}'
            message = (
                f"Login Alert - {brand} Management System\n"
                f"{'='*50}\n\n"
                f"User: {user.username}\n"
                f"Email: {user.email or 'Not provided'}\n"
                f"User Type: {user_type}\n"
                f"Login Time: {time_label} ({tz_name})\n"
                f"IP Address: {ip_address}\n\n"
                f"This is an automated notification.\n"
                f"Please monitor the system for any suspicious activity.\n"
            )
        else:
            subject = f'Logout Alert: {user.username} logged out of {brand}'
            message = (
                f"Logout Alert - {brand} Management System\n"
                f"{'='*50}\n\n"
                f"User: {user.username}\n"
                f"Email: {user.email or 'Not provided'}\n"
                f"User Type: {user_type}\n"
                f"Logout Time: {time_label} ({tz_name})\n"
                f"IP Address: {ip_address}\n\n"
                f"This is an automated notification.\n"
            )

        # fail_silently: never block login behind a slow mail API on Render Free
        send_system_mail(
            subject=subject,
            message=message,
            recipient_list=recipients,
            fail_silently=True,
        )
        logging.info(f"Login/logout notification email sent to {recipients} for {action} by {user.username}")
    except Exception as e:
        logging.exception(f"Failed to send login/logout notification email: {e}")


@receiver(user_logged_in)
def on_user_logged_in(sender, request, user, **kwargs):
    try:
        send_login_logout_notification_email(user, 'LOGIN', request)
    except Exception as e:
        logging.exception(f"Error in login signal handler: {e}")


@receiver(user_logged_out)
def on_user_logged_out(sender, request, user, **kwargs):
    try:
        send_login_logout_notification_email(user, 'LOGOUT', request)
    except Exception as e:
        logging.exception(f"Error in logout signal handler: {e}")
