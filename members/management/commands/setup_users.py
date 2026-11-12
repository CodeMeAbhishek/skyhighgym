"""
Bootstrap VFG user accounts from environment variables.

Creates:
- Admin superuser (credentials set on first login)
- Staff user (credentials set on first login)
- Developer superuser (credentials from env; login alerts skipped)
- Optional second developer staff user (same password; login alerts skipped)
"""

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction

from members.models import UserProfile
from gym_manager.brand import admin_emails, staff_emails, developer_emails


class Command(BaseCommand):
    help = 'Set up VFG user accounts from environment configuration'

    def add_arguments(self, parser):
        parser.add_argument(
            '--keep-existing',
            action='store_true',
            help='Do not delete existing users; only create missing role accounts',
        )

    def handle(self, *args, **options):
        admin_email = (admin_emails() or [''])[0]
        staff_email = (staff_emails() or [''])[0]
        developer_email = (developer_emails() or ['macwinproductions@gmail.com'])[0]
        developer_username = getattr(settings, 'DEVELOPER_USERNAME', 'macwinadmin') or 'macwinadmin'
        developer_password = getattr(settings, 'DEVELOPER_PASSWORD', '') or ''
        developer_alt_username = (getattr(settings, 'DEVELOPER_ALT_USERNAME', '') or '').strip()

        if not admin_email or not staff_email:
            self.stdout.write(self.style.ERROR('ADMIN_EMAIL and STAFF_EMAIL must be set in .env'))
            return

        self.stdout.write(self.style.WARNING('Starting VFG user account setup...'))

        try:
            with transaction.atomic():
                if not options['keep_existing']:
                    user_count = User.objects.count()
                    User.objects.all().delete()
                    self.stdout.write(self.style.SUCCESS(f'Deleted {user_count} existing user(s)'))

                admin_user = self._ensure_pending_account(
                    account_type=UserProfile.ACCOUNT_ADMIN,
                    email=admin_email,
                    is_superuser=True,
                    is_staff=True,
                    placeholder_username='__pending_admin__',
                )
                self._log_account_ready('Admin', admin_user)

                staff_user = self._ensure_pending_account(
                    account_type=UserProfile.ACCOUNT_STAFF,
                    email=staff_email,
                    is_superuser=False,
                    is_staff=True,
                    placeholder_username='__pending_staff__',
                )
                self._log_account_ready('Staff', staff_user)

                if not developer_password:
                    self.stdout.write(self.style.WARNING(
                        'DEVELOPER_PASSWORD is empty — developer account will use an unusable password until set.'
                    ))

                developer = self._ensure_developer(
                    email=developer_email,
                    username=developer_username,
                    password=developer_password,
                    primary=True,
                )
                self.stdout.write(self.style.SUCCESS(
                    f'Developer account ready: {developer.username} ({developer.email}) — login alerts skipped'
                ))

                if developer_alt_username and developer_alt_username.lower() != developer_username.lower():
                    alt = self._ensure_developer(
                        email=developer_email,
                        username=developer_alt_username,
                        password=developer_password,
                        primary=False,
                    )
                    self.stdout.write(self.style.SUCCESS(
                        f'Developer staff account ready: {alt.username} ({alt.email}) — same password, login alerts skipped'
                    ))

                developer_staff_username = (getattr(settings, 'DEVELOPER_STAFF_USERNAME', '') or '').strip()
                developer_staff_password = (getattr(settings, 'DEVELOPER_STAFF_PASSWORD', '') or '').strip()
                if developer_staff_username:
                    if not developer_staff_password:
                        self.stdout.write(self.style.WARNING(
                            'DEVELOPER_STAFF_PASSWORD is empty — macwinstaff-style account not fully usable until set.'
                        ))
                    staff_dev = self._ensure_developer(
                        email=developer_email,
                        username=developer_staff_username,
                        password=developer_staff_password,
                        primary=False,
                        as_superuser=False,
                    )
                    self.stdout.write(self.style.SUCCESS(
                        f'Developer staff (Staff login) ready: {staff_dev.username} — login alerts skipped'
                    ))

                # After a DB reset / user bootstrap, always ensure CRM dropdown data exists
                try:
                    from crm.bootstrap import ensure_crm_defaults
                    crm_result = ensure_crm_defaults(force_check=True)
                    self.stdout.write(self.style.SUCCESS(
                        'CRM defaults ready '
                        f"(sources+{crm_result['sources']}, statuses+{crm_result['statuses']})"
                    ))
                except Exception as crm_exc:
                    self.stdout.write(self.style.WARNING(f'CRM defaults seed skipped: {crm_exc}'))

                # Default Access Levels (Admin / Staff / Viewer) + assignments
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

                self.stdout.write(self.style.SUCCESS('\nSetup complete.'))
                pending = UserProfile.objects.filter(
                    account_type__in=[UserProfile.ACCOUNT_ADMIN, UserProfile.ACCOUNT_STAFF],
                    credentials_configured=False,
                ).exists()
                if pending:
                    self.stdout.write(
                        'Next: open the app and complete first-time username/password setup for Admin and/or Staff.'
                    )
                else:
                    self.stdout.write('Admin and Staff credentials are already configured — use existing desk logins.')
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error during setup: {e}'))
            raise

    def _log_account_ready(self, label, user):
        profile = getattr(user, 'profile', None)
        if profile is None:
            profile = UserProfile.objects.filter(user=user).first()
        if profile and profile.credentials_configured and user.has_usable_password():
            self.stdout.write(self.style.SUCCESS(
                f'{label} account preserved: {user.username} ({user.email})'
            ))
        else:
            self.stdout.write(self.style.SUCCESS(
                f'{label} account ready (first-time setup required): {user.email}'
            ))

    def _ensure_pending_account(self, account_type, email, is_superuser, is_staff, placeholder_username):
        profile = UserProfile.objects.filter(account_type=account_type).select_related('user').first()
        if profile:
            user = profile.user
            user.email = email
            user.is_superuser = is_superuser
            user.is_staff = is_staff
            if not profile.credentials_configured:
                user.username = placeholder_username
                user.set_unusable_password()
            user.save()
            profile.skip_login_notifications = False
            if not profile.credentials_configured:
                profile.credentials_configured = False
            profile.save()
            return user

        user = User(
            username=placeholder_username,
            email=email,
            is_superuser=is_superuser,
            is_staff=is_staff,
        )
        user.set_unusable_password()
        user.save()
        UserProfile.objects.create(
            user=user,
            account_type=account_type,
            credentials_configured=False,
            skip_login_notifications=False,
        )
        return user

    def _ensure_developer(self, email, username, password, primary=True, as_superuser=True):
        """
        Ensure a developer login exists.
        primary=True: the main ACCOUNT_DEVELOPER profile (one canonical row for admin UI).
        primary=False: additional developer login.
        as_superuser=False: Staff-login path (is_staff only, not superuser).
        """
        user = User.objects.filter(username=username).first()
        if not user and primary:
            profile = (
                UserProfile.objects
                .filter(account_type=UserProfile.ACCOUNT_DEVELOPER)
                .select_related('user')
                .first()
            )
            if profile:
                user = profile.user

        if user:
            if user.username != username and not User.objects.filter(username=username).exclude(pk=user.pk).exists():
                user.username = username
            user.email = email
            user.is_superuser = bool(as_superuser)
            user.is_staff = True
            if password:
                user.set_password(password)
            user.save()
        else:
            user = User(
                username=username,
                email=email,
                is_superuser=bool(as_superuser),
                is_staff=True,
            )
            if password:
                user.set_password(password)
            else:
                user.set_unusable_password()
            user.save()

        UserProfile.objects.update_or_create(
            user=user,
            defaults={
                'account_type': UserProfile.ACCOUNT_DEVELOPER,
                'credentials_configured': True,
                'skip_login_notifications': True,
            },
        )
        return user
