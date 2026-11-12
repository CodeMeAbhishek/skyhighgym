"""
Bootstrap Vision Fitness GYM user accounts.

Preserves the classic desk logins from the parent VFG setup_users script:
- admin / Hanuman@623 (Anshsharma0605@gmail.com) — Superuser
- macwinadmin@1812 / yukti (official.riseaboveall@gmail.com) — Superuser
- staff / admin@2025 (visionfitness0605@gmail.com) — Staff

Also optionally creates env-based MacWin developer logins
(DEVELOPER_USERNAME / DEVELOPER_STAFF_*) without wiping member data.
"""

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from members.models import UserProfile
from gym_manager.brand import developer_emails


# Classic accounts from parent: Vision Fitness GYM/members/management/commands/setup_users.py
VFG_CLASSIC_ACCOUNTS = (
    {
        'username': 'admin',
        'email': 'Anshsharma0605@gmail.com',
        'password': 'Hanuman@623',
        'is_superuser': True,
        'is_staff': True,
        'account_type': UserProfile.ACCOUNT_ADMIN,
        'skip_login_notifications': False,
    },
    {
        'username': 'macwinadmin@1812',
        'email': 'official.riseaboveall@gmail.com',
        'password': 'yukti',
        'is_superuser': True,
        'is_staff': True,
        'account_type': UserProfile.ACCOUNT_DEVELOPER,
        'skip_login_notifications': True,
    },
    {
        'username': 'staff',
        'email': 'visionfitness0605@gmail.com',
        'password': 'admin@2025',
        'is_superuser': False,
        'is_staff': True,
        'account_type': UserProfile.ACCOUNT_STAFF,
        'skip_login_notifications': False,
    },
)


class Command(BaseCommand):
    help = 'Set up Vision Fitness GYM user accounts (classic VFG logins preserved)'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset-users',
            action='store_true',
            help='Delete ALL auth users first (does not delete members). Default keeps users and upserts.',
        )
        parser.add_argument(
            '--keep-existing',
            action='store_true',
            help='Deprecated alias: credentials are upserted without deleting by default.',
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.WARNING('Starting Vision Fitness GYM user account setup...'))

        try:
            with transaction.atomic():
                if options['reset_users'] and not options['keep_existing']:
                    user_count = User.objects.count()
                    User.objects.all().delete()
                    self.stdout.write(self.style.SUCCESS(f'Deleted {user_count} existing user(s)'))

                # 1) Classic VFG accounts from parent setup_users.py
                for spec in VFG_CLASSIC_ACCOUNTS:
                    user = self._upsert_account(**spec)
                    self.stdout.write(self.style.SUCCESS(
                        f"Ready: {user.username} ({user.email}) "
                        f"{'Superuser' if user.is_superuser else 'Staff'}"
                    ))

                # 2) Optional extra developer logins from .env (macwinadmin / macwinstaff)
                developer_email = (developer_emails() or ['macwinproductions@gmail.com'])[0]
                developer_username = (getattr(settings, 'DEVELOPER_USERNAME', '') or '').strip()
                developer_password = (getattr(settings, 'DEVELOPER_PASSWORD', '') or '').strip()
                developer_alt = (getattr(settings, 'DEVELOPER_ALT_USERNAME', '') or '').strip()
                classic_usernames = {a['username'].lower() for a in VFG_CLASSIC_ACCOUNTS}

                if developer_username and developer_username.lower() not in classic_usernames:
                    if developer_password:
                        self._upsert_account(
                            username=developer_username,
                            email=developer_email,
                            password=developer_password,
                            is_superuser=True,
                            is_staff=True,
                            account_type=UserProfile.ACCOUNT_DEVELOPER,
                            skip_login_notifications=True,
                        )
                        self.stdout.write(self.style.SUCCESS(
                            f'Env developer ready: {developer_username} (login alerts skipped)'
                        ))
                    else:
                        self.stdout.write(self.style.WARNING(
                            'DEVELOPER_PASSWORD empty — skipped env developer username'
                        ))

                # Do not overwrite classic macwinadmin@1812 password with DEVELOPER_PASSWORD
                if developer_alt and developer_alt.lower() not in classic_usernames:
                    if developer_password:
                        self._upsert_account(
                            username=developer_alt,
                            email=developer_email,
                            password=developer_password,
                            is_superuser=True,
                            is_staff=True,
                            account_type=UserProfile.ACCOUNT_DEVELOPER,
                            skip_login_notifications=True,
                        )

                developer_staff_username = (getattr(settings, 'DEVELOPER_STAFF_USERNAME', '') or '').strip()
                developer_staff_password = (getattr(settings, 'DEVELOPER_STAFF_PASSWORD', '') or '').strip()
                if developer_staff_username and developer_staff_username.lower() not in classic_usernames:
                    if developer_staff_password:
                        self._upsert_account(
                            username=developer_staff_username,
                            email=developer_email,
                            password=developer_staff_password,
                            is_superuser=False,
                            is_staff=True,
                            account_type=UserProfile.ACCOUNT_DEVELOPER,
                            skip_login_notifications=True,
                        )
                        self.stdout.write(self.style.SUCCESS(
                            f'Env developer staff ready: {developer_staff_username}'
                        ))

                try:
                    from crm.bootstrap import ensure_crm_defaults
                    crm_result = ensure_crm_defaults(force_check=True)
                    self.stdout.write(self.style.SUCCESS(
                        'CRM defaults ready '
                        f"(sources+{crm_result['sources']}, statuses+{crm_result['statuses']})"
                    ))
                except Exception as crm_exc:
                    self.stdout.write(self.style.WARNING(f'CRM defaults seed skipped: {crm_exc}'))

                try:
                    from members.enhanced_permissions import ensure_default_roles
                    roles_result = ensure_default_roles(assign_users=True)
                    self.stdout.write(self.style.SUCCESS(
                        'Access levels ready '
                        f"(roles={roles_result['roles_created'] or 'ok'}, "
                        f"matrices+{roles_result['matrices_created']}, "
                        f"assignments+{roles_result['assignments']})"
                    ))
                except Exception as roles_exc:
                    self.stdout.write(self.style.WARNING(f'Access levels seed skipped: {roles_exc}'))

                self.stdout.write(self.style.SUCCESS('\n' + '=' * 60))
                self.stdout.write(self.style.SUCCESS('User Account Setup Complete!'))
                self.stdout.write(self.style.SUCCESS('=' * 60))
                self.stdout.write('\nClassic Superuser Accounts (from parent VFG setup_users):')
                self.stdout.write('  • admin / Hanuman@623 (Anshsharma0605@gmail.com)')
                self.stdout.write('  • macwinadmin@1812 / yukti (official.riseaboveall@gmail.com)')
                self.stdout.write('\nClassic Staff Account:')
                self.stdout.write('  • staff / admin@2025 (visionfitness0605@gmail.com)')
                self.stdout.write(f'\nTotal users: {User.objects.count()}\n')
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error during setup: {e}'))
            raise

    def _upsert_account(
        self,
        *,
        username,
        email,
        password,
        is_superuser,
        is_staff,
        account_type,
        skip_login_notifications,
    ):
        user = User.objects.filter(username=username).first()
        if not user:
            # Prefer reclaiming by email for the same role if username drifted
            profile = (
                UserProfile.objects
                .filter(account_type=account_type, user__email__iexact=email)
                .select_related('user')
                .first()
            )
            if profile and not User.objects.filter(username=username).exclude(pk=profile.user_id).exists():
                user = profile.user
                user.username = username

        if user:
            user.email = email
            user.is_superuser = bool(is_superuser)
            user.is_staff = bool(is_staff)
            user.is_active = True
            user.set_password(password)
            user.save()
        else:
            if is_superuser:
                user = User.objects.create_superuser(
                    username=username,
                    email=email,
                    password=password,
                )
            else:
                user = User.objects.create_user(
                    username=username,
                    email=email,
                    password=password,
                )
                user.is_staff = bool(is_staff)
                user.is_superuser = False
                user.save()

        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'account_type': account_type,
                'credentials_configured': True,
                'skip_login_notifications': bool(skip_login_notifications),
            },
        )
        return user
