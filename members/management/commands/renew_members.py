import openpyxl
import re
from django.core.management.base import BaseCommand
from members.models import Member, MembershipRenewal
from django.db import transaction
import os
from .import_renewals_from_excel import Command as ImportCommand

class Command(BaseCommand):
    help = 'Delete all existing renewal records and reimport from Excel file'

    def add_arguments(self, parser):
        parser.add_argument('file_path', nargs='?', type=str, default='members.xlsx',
                            help='Path to the Excel file to import (default: members.xlsx)')
        parser.add_argument('--sheet', type=str, default='RENEWAL',
                            help='Sheet name to import from (default: RENEWAL)')
        parser.add_argument('--dry-run', action='store_true',
                            help='Run without making database changes')
        parser.add_argument('--fix-uq-sequence', action='store_true',
                            help='Fix UQ sequence numbering before import')
        parser.add_argument('--override-uq', type=int,
                            help='Override UQ sequence to start from this number')

    def fix_uq_numbering(self):
        """Fix UQ sequence by ensuring there are no gaps and next number will be unique"""
        # Get all UQ members
        self.stdout.write("Fixing UQ sequence numbering...")
        uq_members = Member.all_objects.filter(reg_no__startswith='UQ-').order_by('reg_no')
        
        if not uq_members.exists():
            self.stdout.write("No UQ members found - no fix needed")
            return
            
        # Find highest UQ number currently in use
        highest_num = 0
        for member in uq_members:
            try:
                num_match = re.search(r'UQ-(\d+)', member.reg_no)
                if num_match:
                    num = int(num_match.group(1))
                    highest_num = max(highest_num, num)
            except (ValueError, AttributeError):
                pass
                
        # Make sure the next UQ number is higher than the highest in use
        next_num = highest_num + 1
        self.stdout.write(f"Next UQ number will be: UQ-{next_num:03d}")
        
        # Monkey patch the get_next_uq_number method in ImportCommand to use this number
        original_method = ImportCommand.get_next_uq_number
        
        def patched_get_next_uq_number(instance):
            return f'UQ-{next_num:03d}'
            
        ImportCommand.get_next_uq_number = patched_get_next_uq_number
        self.stdout.write(f"Modified UQ sequence generator to start from UQ-{next_num:03d}")
        
        return next_num
        
    def handle(self, *args, **options):
        file_path = options['file_path']
        sheet_name = options['sheet']
        dry_run = options['dry_run']
        fix_uq_sequence = options.get('fix_uq_sequence', False)
        override_uq = options.get('override_uq')
        
        if not os.path.exists(file_path):
            self.stdout.write(self.style.ERROR(f"File not found: {file_path}"))
            return
        
        try:
            # Fix UQ numbering if requested
            if fix_uq_sequence and not dry_run:
                next_num = self.fix_uq_numbering()
                
            # Override UQ numbering if specifically requested
            if override_uq and not dry_run:
                def patched_get_next_uq_number(instance):
                    nonlocal override_uq
                    result = f'UQ-{override_uq:03d}'
                    override_uq += 1
                    return result
                    
                ImportCommand.get_next_uq_number = patched_get_next_uq_number
                self.stdout.write(f"Overriding UQ sequence to start from UQ-{override_uq:03d}")
            
            # Step 1: Delete all existing renewal records
            if not dry_run:
                with transaction.atomic():
                    renewal_count = MembershipRenewal.objects.all().count()
                    MembershipRenewal.objects.all().delete()
                    self.stdout.write(self.style.SUCCESS(f"Deleted {renewal_count} existing renewal records"))
                    
                    # Step 2: Reset renewal counts for all members
                    updated_members = Member.all_objects.all().update(renewal_count=0)
                    self.stdout.write(self.style.SUCCESS(f"Reset renewal count to 0 for {updated_members} members"))
            else:
                renewal_count = MembershipRenewal.objects.all().count()
                self.stdout.write(self.style.WARNING(f"DRY RUN: Would delete {renewal_count} renewal records and reset renewal counts"))
            
            # Step 3: Run the import process
            self.stdout.write(self.style.SUCCESS("Starting fresh import of renewal records..."))
            import_cmd = ImportCommand()
            import_cmd.stdout = self.stdout
            import_cmd.stderr = self.stderr
            import_cmd.style = self.style
            
            try:
                import_cmd.handle(file_path=file_path, sheet=sheet_name, dry_run=dry_run)
                self.stdout.write(self.style.SUCCESS("Reset and import process completed successfully"))
            except Exception as e:
                if "UNIQUE constraint failed: members_member.reg_no" in str(e):
                    self.stdout.write(self.style.ERROR(
                        "Error: Duplicate registration number detected. "
                        "This usually happens when the UQ sequence is out of sync. "
                        "Try running the command with --fix-uq-sequence option or "
                        "use --override-uq=N where N is a number higher than all existing UQ numbers."
                    ))
                else:
                    raise
            
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"Error during reset and import process: {str(e)}"))
