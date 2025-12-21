"""
SMTP utilities for the members app.
"""
from django.conf import settings
from django.core.mail import send_mail
import smtplib

def test_smtp_connection(verbose=False):
    """
    Test the SMTP connection settings by sending a test email.
    Returns a tuple (success, message) where success is a boolean
    indicating if the test was successful, and message contains details.
    """
    admin_email = getattr(settings, 'ADMIN_EMAIL', None)
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', settings.EMAIL_HOST_USER)
    
    if not admin_email:
        return False, "Admin email not configured in settings."
    
    if verbose:
        print(f"SMTP Settings:")
        print(f"  Host: {settings.EMAIL_HOST}")
        print(f"  Port: {settings.EMAIL_PORT}")
        print(f"  TLS: {settings.EMAIL_USE_TLS}")
        # Removed print of sensitive credential information
        print(f"  From: {settings.DEFAULT_FROM_EMAIL.split('@')[0]}@...")
        # Removed print of sensitive admin email information
    
    # Test SMTP connection first without sending an email
    try:
        if verbose:
            print("\nTesting SMTP connection...")
            
        # Connect to the server directly to test authentication
        smtp = smtplib.SMTP(settings.EMAIL_HOST, settings.EMAIL_PORT)
        smtp.ehlo()
        
        if settings.EMAIL_USE_TLS:
            smtp.starttls()
            smtp.ehlo()
            
        smtp.login(settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD)
        smtp.quit()
        
        if verbose:
            print("SMTP connection successful! Sending test email...")
            
        # Now send the actual test email
        subject = "SMTP Test Email"
        message = "This is a test email to verify SMTP settings are working correctly."
        
        send_mail(
            subject=subject,
            message=message,
            from_email=from_email,
            recipient_list=[admin_email],
            fail_silently=False
        )
        
        if verbose:
            print(f"Test email successfully sent to admin")
            
        return True, f"Test email successfully sent to admin"
        
    except Exception as e:
        error_message = str(e)
        if verbose:
            print(f"SMTP test failed: {error_message}")
            
        return False, f"SMTP test failed: {error_message}"
