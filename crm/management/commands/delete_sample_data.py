from django.core.management.base import BaseCommand
from crm.models import Lead, LeadSource, LeadStatus
from django.contrib.auth.models import User

class Command(BaseCommand):
    help = 'Delete sample CRM data'

    def handle(self, *args, **options):
        # Delete all leads except the original one (kaju katli)
        original_lead = Lead.all_objects.filter(first_name='kaju', last_name='katli').first()
        
        if original_lead:
            # Keep the original lead, delete all others
            leads_to_delete = Lead.all_objects.exclude(pk=original_lead.pk)
            deleted_count = leads_to_delete.count()
            leads_to_delete.delete()
            self.stdout.write(f'Deleted {deleted_count} sample leads')
        else:
            # If no original lead found, delete all leads
            deleted_count = Lead.all_objects.count()
            Lead.all_objects.all().delete()
            self.stdout.write(f'Deleted {deleted_count} leads')

        # Delete sample lead sources (keep the original ones if they exist)
        sample_sources = ['Website', 'Social Media', 'Referral', 'Advertisement', 'Walk-in']
        for source_name in sample_sources:
            try:
                source = LeadSource.objects.get(name=source_name)
                # Only delete if it has no leads
                if not source.leads.exists():
                    source.delete()
                    self.stdout.write(f'Deleted sample source: {source_name}')
                else:
                    self.stdout.write(f'Kept source: {source_name} (has leads)')
            except LeadSource.DoesNotExist:
                pass

        # Delete sample lead statuses (keep the original ones if they exist)
        sample_statuses = ['New', 'Contacted', 'Qualified', 'Converted', 'Lost']
        for status_name in sample_statuses:
            try:
                status = LeadStatus.objects.get(name=status_name)
                # Only delete if it has no leads
                if not status.leads.exists():
                    status.delete()
                    self.stdout.write(f'Deleted sample status: {status_name}')
                else:
                    self.stdout.write(f'Kept status: {status_name} (has leads)')
            except LeadStatus.DoesNotExist:
                pass

        # Delete the sample user if it exists and has no leads
        try:
            sample_user = User.objects.get(username='staff')
            if not sample_user.assigned_leads.exists():
                sample_user.delete()
                self.stdout.write('Deleted sample user: staff')
            else:
                self.stdout.write('Kept user: staff (has assigned leads)')
        except User.DoesNotExist:
            pass

        self.stdout.write(
            self.style.SUCCESS('Successfully cleaned up sample CRM data!')
        )
