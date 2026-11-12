from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_crm_defaults(sender, **kwargs):
    """After migrate/flush, ensure CRM dropdown data exists."""
    import os
    if os.environ.get('VisionFitnessGYM_SKIP_SEED', '').strip().lower() in ('1', 'true', 'yes', 'on'):
        return
    if kwargs.get('app_config') and kwargs['app_config'].name != 'crm':
        return
    try:
        from crm.bootstrap import ensure_crm_defaults

        result = ensure_crm_defaults(force_check=True)
        verbosity = kwargs.get('verbosity', 1)
        if verbosity and (result['sources'] or result['statuses'] or result['settings_updated']):
            print(
                f"CRM defaults seeded "
                f"(sources+{result['sources']}, statuses+{result['statuses']}, "
                f"settings_updated={result['settings_updated']})"
            )
    except Exception as exc:
        # Never block migrate on seed failure
        if kwargs.get('verbosity', 1):
            print(f'CRM default seed skipped: {exc}')


class CrmConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'crm'
    verbose_name = 'Customer Relationship Management'

    def ready(self):
        try:
            import crm.signals  # noqa: F401
        except Exception:
            pass

        post_migrate.connect(_seed_crm_defaults, sender=self)
