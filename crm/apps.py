from django.apps import AppConfig


class CrmConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'crm'
    verbose_name = 'Customer Relationship Management'

    def ready(self):
        # Import signal handlers
        try:
            import crm.signals  # noqa: F401
        except Exception:
            # Avoid crashing app startup if migrations are running
            pass