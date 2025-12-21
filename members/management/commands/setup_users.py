"""
Management command to set up user accounts for Vision Fitness GYM application.
This command:
1. Removes all existing users
2. Creates two superuser accounts (admin, macwinadmin@1812)
3. Creates one staff account (staff)
"""

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.db import transaction


class Command(BaseCommand):
    help = 'Set up Vision Fitness GYM user accounts'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.WARNING('Starting user account setup...'))
        
        try:
            with transaction.atomic():
                # Step 1: Delete all existing users
                user_count = User.objects.count()
                User.objects.all().delete()
                self.stdout.write(self.style.SUCCESS(f'✓ Deleted {user_count} existing user(s)'))
                
                # Step 2: Create superuser accounts
                superuser1 = User.objects.create_superuser(
                    username='admin',
                    email='Anshsharma0605@gmail.com',
                    password='Hanuman@623'
                )
                self.stdout.write(self.style.SUCCESS(f'✓ Created superuser: {superuser1.username} ({superuser1.email})'))
                
                superuser2 = User.objects.create_superuser(
                    username='macwinadmin@1812',
                    email='official.riseaboveall@gmail.com',
                    password='yukti'
                )
                self.stdout.write(self.style.SUCCESS(f'✓ Created superuser: {superuser2.username} ({superuser2.email})'))
                
                # Step 3: Create staff accounts
                staff_user1 = User.objects.create_user(
                    username='staff',
                    email='visionfitness0605@gmail.com',
                    password='admin@2025'
                )
                staff_user1.is_staff = True
                staff_user1.save()
                self.stdout.write(self.style.SUCCESS(f'✓ Created staff user: {staff_user1.username} ({staff_user1.email})'))
                
                # Summary
                self.stdout.write(self.style.SUCCESS('\n' + '='*60))
                self.stdout.write(self.style.SUCCESS('User Account Setup Complete!'))
                self.stdout.write(self.style.SUCCESS('='*60))
                self.stdout.write('\nSuperuser Accounts:')
                self.stdout.write(f'  • admin / Hanuman@623 (Anshsharma0605@gmail.com)')
                self.stdout.write(f'  • macwinadmin@1812 / yukti (official.riseaboveall@gmail.com)')
                self.stdout.write('\nStaff Accounts:')
                self.stdout.write(f'  • staff / admin@2025 (visionfitness0605@gmail.com)')
                self.stdout.write('\nTotal users: 3\n')
                
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error during setup: {e}'))
            raise
