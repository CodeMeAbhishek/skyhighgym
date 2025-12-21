from django.db.models.signals import post_save
from django.dispatch import receiver
from django.conf import settings

from .models import SMTPSettings

@receiver(post_save, sender=SMTPSettings)
def update_email_settings(sender, instance, created, **kwargs):
    """
    When SMTPSettings are saved, update Django's settings dynamically
    """
    settings.EMAIL_HOST = instance.email_host
    settings.EMAIL_PORT = instance.email_port
    settings.EMAIL_USE_TLS = instance.email_use_tls
    settings.EMAIL_HOST_USER = instance.email_host_user
    settings.EMAIL_HOST_PASSWORD = instance.email_host_password
    settings.DEFAULT_FROM_EMAIL = instance.email_host_user
    settings.ADMIN_EMAIL = instance.admin_email
