from django.apps import AppConfig


class MembersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'members'
    
    def ready(self):
        import members.signals # Import signals here
        import members.smtp_signals # Import SMTP signals
