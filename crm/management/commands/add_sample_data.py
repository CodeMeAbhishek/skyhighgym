from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from crm.models import Lead, LeadSource, LeadStatus
from datetime import datetime, timedelta
import random

class Command(BaseCommand):
    help = 'Add sample CRM data for testing analytics'

    def handle(self, *args, **options):
        # Create sample lead sources if they don't exist
        sources_data = [
            {'name': 'Website', 'description': 'Company website'},
            {'name': 'Social Media', 'description': 'Facebook, Instagram, etc.'},
            {'name': 'Referral', 'description': 'Word of mouth'},
            {'name': 'Advertisement', 'description': 'Online/Offline ads'},
            {'name': 'Walk-in', 'description': 'Direct visit'},
        ]
        
        sources = []
        for source_data in sources_data:
            source, created = LeadSource.objects.get_or_create(
                name=source_data['name'],
                defaults={'description': source_data['description']}
            )
            sources.append(source)
            if created:
                self.stdout.write(f'Created source: {source.name}')

        # Create sample lead statuses if they don't exist
        statuses_data = [
            {'name': 'New', 'color': '#007bff', 'is_final': False, 'order': 1},
            {'name': 'Contacted', 'color': '#6c757d', 'is_final': False, 'order': 2},
            {'name': 'Qualified', 'color': '#17a2b8', 'is_final': False, 'order': 3},
            {'name': 'Converted', 'color': '#28a745', 'is_final': True, 'order': 4},
            {'name': 'Lost', 'color': '#dc3545', 'is_final': True, 'order': 5},
        ]
        
        statuses = []
        for status_data in statuses_data:
            status, created = LeadStatus.objects.get_or_create(
                name=status_data['name'],
                defaults=status_data
            )
            statuses.append(status)
            if created:
                self.stdout.write(f'Created status: {status.name}')

        # Get or create a user for assignment
        user, created = User.objects.get_or_create(
            username='staff',
            defaults={'email': 'staff@visionfitness0605.example', 'first_name': 'Staff', 'last_name': 'User'}
        )
        if created:
            user.set_password('password123')
            user.save()

        # Sample lead names
        first_names = ['John', 'Jane', 'Mike', 'Sarah', 'David', 'Lisa', 'Chris', 'Emma', 'Alex', 'Maria']
        last_names = ['Smith', 'Johnson', 'Williams', 'Brown', 'Jones', 'Garcia', 'Miller', 'Davis', 'Rodriguez', 'Martinez']
        
        # Create sample leads
        for i in range(20):
            first_name = random.choice(first_names)
            last_name = random.choice(last_names)
            
            # Create lead with random data
            lead = Lead.objects.create(
                first_name=first_name,
                last_name=last_name,
                email=f'{first_name.lower()}.{last_name.lower()}@example.com',
                phone=f'9{random.randint(10000000, 99999999)}',
                gender=random.choice(['M', 'F', 'O']),
                age=random.randint(18, 65),
                address=f'{random.randint(1, 999)} Main St',
                city='Sample City',
                pincode=f'{random.randint(100000, 999999)}',
                source=random.choice(sources),
                status=random.choice(statuses),
                priority=random.choice(['LOW', 'MEDIUM', 'HIGH', 'URGENT']),
                assigned_to=user if random.choice([True, False]) else None,
                interested_in=random.choice(['Weight Training', 'Cardio', 'Yoga', 'Personal Training', 'Group Classes']),
                budget_range=random.choice(['5000-10000', '10000-20000', '20000+']),
                preferred_time=random.choice(['Morning', 'Evening', 'Anytime']),
                notes=f'Sample lead {i+1} - interested in fitness',
                created_at=datetime.now() - timedelta(days=random.randint(0, 30))
            )
            
            self.stdout.write(f'Created lead: {lead.full_name}')

        self.stdout.write(
            self.style.SUCCESS('Successfully added sample CRM data!')
        )
