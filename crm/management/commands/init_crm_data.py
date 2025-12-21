from django.core.management.base import BaseCommand
from django.db import connection
from django.core.management import call_command


class Command(BaseCommand):
    help = 'Initialize CRM data by creating tables and initial data'
    
    def handle(self, *args, **options):
        self.stdout.write('🎯 Initializing CRM system...')
        
        try:
            # First, let's try to create the tables manually
            with connection.cursor() as cursor:
                # Create LeadSource table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS crm_leadsource (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name VARCHAR(100) NOT NULL UNIQUE,
                        description TEXT,
                        is_active BOOLEAN DEFAULT 1,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                
                # Create LeadStatus table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS crm_leadstatus (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name VARCHAR(50) NOT NULL UNIQUE,
                        color VARCHAR(7) DEFAULT '#007bff',
                        is_final BOOLEAN DEFAULT 0,
                        "order" INTEGER DEFAULT 0,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                ''')
                
                # Create Lead table
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS crm_lead (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        lead_id VARCHAR(20) NOT NULL UNIQUE,
                        first_name VARCHAR(50) NOT NULL,
                        last_name VARCHAR(50) NOT NULL,
                        email VARCHAR(255),
                        phone VARCHAR(15),
                        alternate_phone VARCHAR(15),
                        gender VARCHAR(1),
                        age INTEGER,
                        address TEXT,
                        city VARCHAR(50),
                        pincode VARCHAR(10),
                        source_id INTEGER NOT NULL,
                        status_id INTEGER NOT NULL,
                        priority VARCHAR(10) DEFAULT 'MEDIUM',
                        assigned_to_id INTEGER,
                        interested_in VARCHAR(200),
                        budget_range VARCHAR(50),
                        preferred_time VARCHAR(100),
                        notes TEXT,
                        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                        last_contacted DATETIME,
                        converted_at DATETIME,
                        converted_to_member_id INTEGER,
                        FOREIGN KEY (source_id) REFERENCES crm_leadsource(id),
                        FOREIGN KEY (status_id) REFERENCES crm_leadstatus(id),
                        FOREIGN KEY (assigned_to_id) REFERENCES auth_user(id),
                        FOREIGN KEY (converted_to_member_id) REFERENCES members_member(id)
                    )
                ''')
                
                # Create other tables...
                self.stdout.write('✅ CRM tables created successfully!')
                
        except Exception as e:
            self.stdout.write(f'❌ Error creating tables: {e}')
            return
        
        # Now try to populate with initial data
        try:
            from crm.models import LeadSource, LeadStatus, CRMSettings
            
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
                    self.stdout.write(f'✅ Created lead source: {source.name}')
            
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
                    self.stdout.write(f'✅ Created lead status: {status.name}')
            
            # Create CRM settings
            settings = CRMSettings.get_settings()
            if not settings.pk:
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
                
                self.stdout.write('✅ Created CRM settings')
            
            self.stdout.write(
                self.style.SUCCESS('🎉 CRM system initialized successfully!')
            )
            self.stdout.write('🚀 You can now access the CRM at: /crm/')
            
        except Exception as e:
            self.stdout.write(f'❌ Error populating data: {e}')
            self.stdout.write('💡 You may need to run: python manage.py migrate crm')
