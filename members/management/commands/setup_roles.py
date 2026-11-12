"""
Management command to create default roles and permissions.
"""
from django.core.management.base import BaseCommand

from members.enhanced_permissions import ensure_default_roles


class Command(BaseCommand):
    help = 'Create default roles and assign Admin/Staff roles to users'

    def add_arguments(self, parser):
        parser.add_argument(
            '--assign-admin',
            action='store_true',
            help='Assign roles to users (default behavior; kept for compatibility)',
        )
        parser.add_argument(
            '--no-assign',
            action='store_true',
            help='Only create roles/matrices; do not assign to users',
        )

    def handle(self, *args, **options):
        self.stdout.write('Creating default roles...')
        result = ensure_default_roles(assign_users=not options['no_assign'])
        self.stdout.write(
            f"Roles created: {result['roles_created'] or 'none (already present)'}, "
            f"matrices+{result['matrices_created']}, "
            f"assignments+{result['assignments']}"
        )
        self.stdout.write(self.style.SUCCESS('Successfully created default roles and permissions!'))
