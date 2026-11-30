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

        # Punch ingest is now cloud ADMS-only:
        #   eSSL X2008 → adms.skyhighgym.fitness (Cloudflare Worker) → /iclock/cdata.aspx
        # The Fly background puller is decommissioned; nothing to start here.
