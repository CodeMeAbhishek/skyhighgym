"""Clear mobile vault PINs so the account sets a new one on the next vault open."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from members.models import MobileStaffToken, VaultPin


class Command(BaseCommand):
    help = 'Clear the mobile vault PIN + lockout for one account (--email) or for every account.'

    def add_arguments(self, parser):
        parser.add_argument('--email', help='Only reset this account (login email).')

    def handle(self, *args, **options):
        email = (options.get('email') or '').strip()
        pins = VaultPin.objects.all()
        tokens = MobileStaffToken.objects.filter(vault_unlocked_until__isnull=False)
        if email:
            user = get_user_model().objects.filter(email__iexact=email).first()
            if user is None:
                raise CommandError(f'No user with email {email}.')
            pins = pins.filter(user=user)
            tokens = tokens.filter(user=user)
        cleared, _ = pins.delete()
        closed = tokens.update(vault_unlocked_until=None)
        self.stdout.write(self.style.SUCCESS(
            f'Vault PINs cleared: {cleared}. Open vaults locked: {closed}. '
            'Next vault open on the phone asks for a new PIN.'
        ))
