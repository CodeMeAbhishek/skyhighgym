from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from crm.models import LeadSource, LeadStatus, CRMSettings


class Command(BaseCommand):
    help = 'Set up initial CRM data (lead sources, statuses, and settings)'
    
    def handle(self, *args, **options):
        self.stdout.write('Setting up CRM system...')
        
        # Create default lead sources
        sources_data = [
            {'name': 'Walk-in', 'description': 'Customer walked into the gym'},
            {'name': 'Referral', 'description': 'Referred by existing member'},
            {'name': 'Social Media', 'description': 'Found through social media'},
            {'name': 'Website', 'description': 'Contacted through website'},
            {'name': 'Advertisement', 'description': 'Saw advertisement'},
            {'name': 'Phone Call', 'description': 'Called the gym directly'},
            {'name': 'Other', 'description': 'Other source'},
        ]
        
        for source_data in sources_data:
            source, created = LeadSource.objects.get_or_create(
                name=source_data['name'],
                defaults={'description': source_data['description']}
            )
            if created:
                self.stdout.write(f'Created lead source: {source.name}')
            else:
                self.stdout.write(f'Lead source already exists: {source.name}')
        
        # Create default lead statuses
        statuses_data = [
            {'name': 'New', 'color': '#007bff', 'is_final': False, 'order': 1},
            {'name': 'Contacted', 'color': '#17a2b8', 'is_final': False, 'order': 2},
            {'name': 'Qualified', 'color': '#ffc107', 'is_final': False, 'order': 3},
            {'name': 'Proposal Sent', 'color': '#fd7e14', 'is_final': False, 'order': 4},
            {'name': 'Negotiation', 'color': '#6f42c1', 'is_final': False, 'order': 5},
            {'name': 'Converted', 'color': '#28a745', 'is_final': True, 'order': 6},
            {'name': 'Lost', 'color': '#dc3545', 'is_final': True, 'order': 7},
        ]
        
        for status_data in statuses_data:
            status, created = LeadStatus.objects.get_or_create(
                name=status_data['name'],
                defaults={
                    'color': status_data['color'],
                    'is_final': status_data['is_final'],
                    'order': status_data['order']
                }
            )
            if created:
                self.stdout.write(f'Created lead status: {status.name}')
            else:
                self.stdout.write(f'Lead status already exists: {status.name}')
        
        # Create CRM settings
        settings = CRMSettings.get_settings()
        if not settings.pk:
            # Set default values
            default_source = LeadSource.objects.filter(name='Walk-in').first()
            default_status = LeadStatus.objects.filter(name='New').first()
            
            settings.default_lead_source = default_source
            settings.default_lead_status = default_status
            settings.auto_assign_leads = False
            settings.default_follow_up_days = 3
            settings.stale_lead_days = 7
            settings.email_notifications = True
            settings.task_reminders = True
            settings.save()
            
            self.stdout.write('Created CRM settings')
        else:
            self.stdout.write('CRM settings already exist')
        
        self.stdout.write(
            self.style.SUCCESS('CRM setup completed successfully!')
        )
