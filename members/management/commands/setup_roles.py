"""
Management command to create default roles and permissions.
"""
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from members.models import Role, UserRole, PermissionMatrix
from members.enhanced_permissions import create_default_roles, assign_role_to_user


class Command(BaseCommand):
    help = 'Create default roles and assign admin role to superusers'

    def add_arguments(self, parser):
        parser.add_argument(
            '--assign-admin',
            action='store_true',
            help='Assign admin role to all superusers',
        )

    def handle(self, *args, **options):
        self.stdout.write('Creating default roles...')
        
        # Create default roles
        create_default_roles()
        
        # Create permission matrices for each role
        self.create_permission_matrices()
        
        if options['assign_admin']:
            self.assign_admin_roles()
        
        self.stdout.write(
            self.style.SUCCESS('Successfully created default roles and permissions!')
        )

    def create_permission_matrices(self):
        """Create permission matrices for each role."""
        try:
            # Get roles
            admin_role = Role.objects.get(name='Admin')
            staff_role = Role.objects.get(name='Staff')
            viewer_role = Role.objects.get(name='Viewer')
            
            # Define permission matrices
            permission_data = [
                {
                    'role': admin_role,
                    'model_name': 'Member',
                    'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
                    'can_export': True, 'can_audit': True
                },
                {
                    'role': admin_role,
                    'model_name': 'PaymentHistory',
                    'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
                    'can_export': True, 'can_audit': True
                },
                {
                    'role': admin_role,
                    'model_name': 'MemberMembership',
                    'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': True,
                    'can_export': True, 'can_audit': True
                },
                {
                    'role': staff_role,
                    'model_name': 'Member',
                    'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
                    'can_export': True, 'can_audit': False
                },
                {
                    'role': staff_role,
                    'model_name': 'PaymentHistory',
                    'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
                    'can_export': True, 'can_audit': False
                },
                {
                    'role': staff_role,
                    'model_name': 'MemberMembership',
                    'can_view': True, 'can_add': True, 'can_change': True, 'can_delete': False,
                    'can_export': True, 'can_audit': False
                },
                {
                    'role': viewer_role,
                    'model_name': 'Member',
                    'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
                    'can_export': False, 'can_audit': False
                },
                {
                    'role': viewer_role,
                    'model_name': 'PaymentHistory',
                    'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
                    'can_export': False, 'can_audit': False
                },
                {
                    'role': viewer_role,
                    'model_name': 'MemberMembership',
                    'can_view': True, 'can_add': False, 'can_change': False, 'can_delete': False,
                    'can_export': False, 'can_audit': False
                },
            ]
            
            for perm_data in permission_data:
                PermissionMatrix.objects.get_or_create(
                    role=perm_data['role'],
                    model_name=perm_data['model_name'],
                    defaults=perm_data
                )
            
            self.stdout.write('Created permission matrices for all roles.')
            
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'Error creating permission matrices: {e}')
            )

    def assign_admin_roles(self):
        """Assign admin role to all superusers."""
        try:
            admin_role = Role.objects.get(name='Admin')
            superusers = User.objects.filter(is_superuser=True)
            
            for user in superusers:
                try:
                    assign_role_to_user(user, 'Admin')
                    self.stdout.write(f'Assigned admin role to {user.username}')
                except Exception as e:
                    self.stdout.write(
                        self.style.WARNING(f'Could not assign admin role to {user.username}: {e}')
                    )
            
            self.stdout.write('Admin roles assigned to superusers.')
            
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f'Error assigning admin roles: {e}')
            )
