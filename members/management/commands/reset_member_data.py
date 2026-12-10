from django.core.management.base import BaseCommand
from members.models import MemberMembership, PaymentHistory, Member, PaymentAuditLog, AuditLog, ActivityLog


class Command(BaseCommand):
    help = 'Delete all member-related data (keep auth users).'

    def handle(self, *args, **options):
        # Order matters due to FKs
        deleted = {}
        for model in [PaymentAuditLog, PaymentHistory, MemberMembership, ActivityLog, AuditLog]:
            count, _ = model.objects.all().delete()
            deleted[model.__name__] = count
        count, _ = Member.all_objects.all().delete()
        deleted['Member'] = count

        self.stdout.write(self.style.SUCCESS('Deleted member-related data:'))
        for k, v in deleted.items():
            self.stdout.write(f'  {k}: {v}')


