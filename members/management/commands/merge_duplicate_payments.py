from django.core.management.base import BaseCommand
from django.db.models import Count
from members.models import PaymentHistory

class Command(BaseCommand):
    help = 'Merges duplicate payment records for the same member and date'

    def handle(self, *args, **options):
        # Find all duplicate payment records
        duplicates = PaymentHistory.all_objects.values('member_id', 'payment_date').annotate(
            count=Count('id')
        ).filter(count__gt=1)

        total_merged = 0
        for duplicate in duplicates:
            # Get all payments for this member and date
            payments = PaymentHistory.all_objects.filter(
                member_id=duplicate['member_id'],
                payment_date=duplicate['payment_date']
            ).order_by('id')

            # Keep the first payment and merge notes from others
            first_payment = payments.first()
            notes = []
            for payment in payments[1:]:
                if payment.notes:
                    notes.append(payment.notes)
                payment.delete()

            # Update the first payment's notes if we collected any
            if notes:
                first_payment.notes = first_payment.notes + "\n" + "\n".join(notes)
                first_payment.save()
                total_merged += 1

        self.stdout.write(self.style.SUCCESS(f'Successfully merged {total_merged} duplicate payment records')) 