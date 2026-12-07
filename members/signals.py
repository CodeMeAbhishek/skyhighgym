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
    gym_accent_color,
    gym_branch,
    gym_name,
    login_notify_emails,
    should_skip_login_notification,
)
from members.utils.mail import send_client_templated_mail


def send_login_logout_notification_email(user, action, request=None):
    """Send HTML email notification for login/logout (includes branch name)."""
    if should_skip_login_notification(user):
        logging.info(f"Skipping login/logout notification for user: {getattr(user, 'username', None)}")
        return

    from members.utils.notify_gates import owner_login_email_allowed

    if not owner_login_email_allowed():
        logging.info('Skipping login/logout alert: Configuration → Allow Login Alerts is off')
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
        branch = gym_branch()

        if request:
            ip_address = request.META.get('REMOTE_ADDR', 'Unknown')
            x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
            if x_forwarded_for:
                ip_address = x_forwarded_for.split(',')[0].strip()

        action_label = 'Login' if action == 'LOGIN' else 'Logout'
        subject = f'{action_label} Alert: {user.username} @ {brand} ({branch} branch)'
        context = {
            'action': action,
            'action_label': action_label,
            'gym_name': brand,
            'branch': branch,
            'accent': gym_accent_color(),
            'username': user.username,
            'email': user.email or 'Not provided',
            'user_type': user_type,
            'time_label_name': f'{action_label} time',
            'time_label': time_label,
            'tz_name': tz_name,
            'ip_address': ip_address,
        }

        # Domain From (noreply@skyhighgym.fitness). fail_silently: never block login.
        send_client_templated_mail(
            subject=subject,
            template_base='emails/login_alert',
            context=context,
            recipient_list=recipients,
            fail_silently=True,
        )
        logging.info(
            f"Login/logout notification email sent to {recipients} for {action} "
            f"by {user.username} ({branch} branch)"
        )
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


from django.db.models.signals import pre_delete


@receiver(pre_delete, sender=Member)
def purge_member_readers_on_delete(sender, instance, **kwargs):
    """
    Catch every Member delete path (UI DeleteView, admin, shell, queryset.delete).

    Django 5 DeleteView never calls view.delete() — it only deletes the model —
    so reader cleanup must live here, not on the view.
    """
    import logging

    try:
        from members.utils.device_access import remove_member_from_readers

        pin = getattr(instance, 'terminal_pin', '') or ''
        remove_member_from_readers(
            instance,
            detail=f'auto: member deleted from software (PIN {pin})' if pin else 'auto: member deleted from software',
            record_log=False,  # pre_delete: collector already ran — do not create DeviceCommandLog
        )
    except Exception:
        logging.getLogger(__name__).exception(
            'pre_delete reader purge failed for member pk=%s', getattr(instance, 'pk', None)
        )
