from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings

from .models import SMTPSettings


@receiver(post_save, sender=SMTPSettings)
def update_email_settings(sender, instance, created, **kwargs):
    """
    SMTPSettings store the CLIENT invoice SMTP only.
    Never overwrite system/developer EMAIL_* used for OTPs/alerts/backups.
    """
    settings.CLIENT_EMAIL_HOST = instance.email_host
    settings.CLIENT_EMAIL_PORT = instance.email_port
    settings.CLIENT_EMAIL_USE_TLS = instance.email_use_tls
    settings.CLIENT_EMAIL_HOST_USER = instance.email_host_user
    settings.CLIENT_EMAIL_HOST_PASSWORD = instance.email_host_password
    settings.CLIENT_DEFAULT_FROM_EMAIL = instance.email_host_user
    if instance.admin_email:
        settings.ADMIN_EMAIL = instance.admin_email
