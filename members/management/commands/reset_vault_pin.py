"""Clear the owner vault PIN so the next owner to open the vault on the phone sets a new one."""
from django.core.management.base import BaseCommand
from django.utils import timezone

from members.models import GymProfileSettings, MobileStaffToken


class Command(BaseCommand):
    help = 'Clear the mobile vault PIN and lockout (owner sets a new PIN on next open).'

    def handle(self, *args, **options):
        gym = GymProfileSettings.load()
        GymProfileSettings.objects.filter(pk=gym.pk).update(
            vault_pin_hash='',
            vault_failed_attempts=0,
            vault_locked_until=None,
            updated_at=timezone.now(),
        )
        closed = MobileStaffToken.objects.filter(vault_unlocked_until__isnull=False).update(
            vault_unlocked_until=None
        )
        self.stdout.write(self.style.SUCCESS(
            f'Vault PIN cleared. Open vaults locked: {closed}. '
            'The next owner to open the vault on the phone will be asked to create a PIN.'
        ))
