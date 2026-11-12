"""
Email connectivity tests for the members app.

Tests system (developer) and client (invoice) mail — HTTPS API when configured,
otherwise SMTP.
"""
from django.conf import settings

from members.utils.mail import (
    client_email_ready,
    client_from_email,
    email_api_configured,
    send_client_mail,
    send_system_mail,
    system_from_email,
    use_system_smtp,
)
from members.utils.email_helpers import get_admin_emails


def test_smtp_connection(verbose=False, which='system'):
    """
    Test mail settings.
    which: 'system' (developer OTP/alerts/backups) or 'client' (invoice / gym mail)
    Returns (success, message).
    """
    recipients = get_admin_emails()
    if not recipients:
        return False, "Admin email not configured in settings."

    if which == 'client':
        from_email = client_from_email()
        label = 'client invoice'
        if not client_email_ready():
            return False, (
                f"{label} email is not configured. "
                "Set RESEND_API_KEY (web) or CLIENT_EMAIL_* (desk)."
            )
    else:
        from_email = system_from_email()
        label = 'system/developer'
        if use_system_smtp():
            pass  # developer Gmail SMTP
        elif email_api_configured():
            pass  # API key is present (Render)
        elif not (settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD):
            return False, f"{label} SMTP is not configured."

    if which == 'client':
        use_api = email_api_configured()
    else:
        # Desk: developer Gmail SMTP for OTP/backups even when Resend is on for invoices
        use_api = email_api_configured() and not use_system_smtp()

    if verbose:
        backend = 'https-api' if use_api else 'smtp'
        print(f"Mail Settings ({label}, {backend}):")
        print(f"  From: {(from_email or '').split('@')[0]}@...")

    try:
        if use_api:
            if verbose:
                print(f"\nTesting {label} via email API...")
            if which == 'client':
                send_client_mail(
                    subject=f"Email Test ({label})",
                    message=f"This is a test of the {label} email settings (HTTPS API).",
                    recipient_list=recipients,
                    fail_silently=False,
                )
            else:
                send_system_mail(
                    subject=f"Email Test ({label})",
                    message=f"This is a test of the {label} email settings (HTTPS API).",
                    recipient_list=recipients,
                    fail_silently=False,
                )
            return True, f"Test email successfully sent via {label} API to admin"

        # Desk / EXE: raw SMTP handshake then send
        import smtplib

        if which == 'client':
            host = getattr(settings, 'CLIENT_EMAIL_HOST', '')
            port = getattr(settings, 'CLIENT_EMAIL_PORT', 587)
            use_tls = getattr(settings, 'CLIENT_EMAIL_USE_TLS', True)
            user = getattr(settings, 'CLIENT_EMAIL_HOST_USER', '')
            password = getattr(settings, 'CLIENT_EMAIL_HOST_PASSWORD', '')
        else:
            host = settings.EMAIL_HOST
            port = settings.EMAIL_PORT
            use_tls = settings.EMAIL_USE_TLS
            user = settings.EMAIL_HOST_USER
            password = settings.EMAIL_HOST_PASSWORD

        if verbose:
            print(f"\nTesting {label} SMTP connection...")
            print(f"  Host: {host}:{port} TLS={use_tls}")

        smtp = smtplib.SMTP(host, port)
        smtp.ehlo()
        if use_tls:
            smtp.starttls()
            smtp.ehlo()
        smtp.login(user, password)
        smtp.quit()

        if which == 'client':
            send_client_mail(
                subject=f"SMTP Test Email ({label})",
                message=f"This is a test of the {label} SMTP settings.",
                recipient_list=recipients,
                fail_silently=False,
            )
        else:
            send_system_mail(
                subject=f"SMTP Test Email ({label})",
                message=f"This is a test of the {label} SMTP settings.",
                recipient_list=recipients,
                fail_silently=False,
            )

        if verbose:
            print("Test email successfully sent to admin")

        return True, f"Test email successfully sent via {label} SMTP to admin"
    except Exception as e:
        error_message = str(e)
        if verbose:
            print(f"Mail test failed: {error_message}")
        return False, f"{label} mail test failed: {error_message}"
