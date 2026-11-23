from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed_default_roles(sender, **kwargs):
    """After migrate, ensure Access Levels exist (same idea as CRM sources)."""
    import os
    if os.environ.get('SkyhighGym_SKIP_SEED', '').strip().lower() in ('1', 'true', 'yes', 'on'):
        return
    if kwargs.get('app_config') and kwargs['app_config'].name != 'members':
        return
    try:
        from members.enhanced_permissions import ensure_default_roles

        result = ensure_default_roles(assign_users=True)
        verbosity = kwargs.get('verbosity', 1)
        if verbosity and (result['roles_created'] or result['matrices_created'] or result['assignments']):
            print(
                f"Default roles seeded "
                f"(roles={result['roles_created']}, matrices+{result['matrices_created']}, "
                f"assignments+{result['assignments']})"
            )
    except Exception as exc:
        if kwargs.get('verbosity', 1):
            print(f'Default roles seed skipped: {exc}')


class MembersConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'members'

    def ready(self):
        import members.signals  # noqa: F401
        import members.smtp_signals  # noqa: F401
        post_migrate.connect(_seed_default_roles, sender=self)

        # Real flow: device → Fly → local desk pull (no device Cloud Server change).
        import os
        import sys

        run_main = os.environ.get('RUN_MAIN')
        # Skip autoreload parent; allow EXE / --noreload / migrate-free runtime.
        if 'migrate' in sys.argv or 'makemigrations' in sys.argv:
            return
        if run_main == 'false':
            return
        try:
            from members.utils.punch_pull import start_background_puller

            if start_background_puller():
                import logging
                logging.getLogger(__name__).info('Fly punch puller enabled')
        except Exception as exc:  # noqa: BLE001
            import logging
            logging.getLogger(__name__).warning('Fly punch puller not started: %s', exc)
