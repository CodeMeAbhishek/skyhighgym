from django.db import models
from django.utils import timezone # Import timezone for default dates
from datetime import date, timedelta # Import date and timedelta for status calculation
from dateutil.relativedelta import relativedelta # Import relativedelta for accurate month addition

class PaymentHistory(models.Model):
    PAYMENT_TYPE_CHOICES = [
        ('GYM', 'Gym'),
        ('PP', 'Personal Programme'),
    ]
    member = models.ForeignKey('Member', on_delete=models.CASCADE, related_name='payments')
    # Optional link to a specific membership period
    period = models.ForeignKey('MemberMembership', on_delete=models.SET_NULL, null=True, blank=True, related_name='payments')
    payment_date = models.DateField(default=timezone.now, null=True, blank=True)
    notes = models.TextField(blank=True, help_text="Optional notes about this payment")
    amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    rem_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    payment_type = models.CharField(max_length=10, choices=PAYMENT_TYPE_CHOICES, default='GYM')
    # Payment metadata
    payment_method = models.CharField(max_length=50, blank=True, choices=[
        ('CASH', 'Cash'),
        ('CARD', 'Card'),
        ('UPI', 'UPI'),
        ('BANK_TRANSFER', 'Bank Transfer')
    ])
    transaction_id = models.CharField(max_length=100, blank=True)

    # Optional link for refunds to reference the original successful payment
    refers_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='refunds')

    def __str__(self):
        return f"{self.member.name} - Payment on {self.payment_date} ({self.get_payment_type_display()})"

    class Meta:
        ordering = ['-payment_date']
        verbose_name_plural = "Payment histories"

    # --- Validation and reconciliation ---
    def clean(self):
        from django.core.exceptions import ValidationError
        # Amounts must be non-negative numbers when provided
        if self.amount is None or self.amount < 0:
            raise ValidationError('Amount must be a non-negative number.')
        if self.rem_amount is not None and self.rem_amount < 0:
            raise ValidationError('Remaining amount cannot be negative.')

        # Refund validation
        if self.refers_to:
            if self.payment_type != self.refers_to.payment_type:
                raise ValidationError('Refund type must match the original payment type.')
            # Ensure refund does not exceed refundable remainder
            already_refunded = (self.refers_to.refunds
                .aggregate(total=models.Sum('amount'))['total'] or 0)
            if self.amount <= 0 or self.amount > (self.refers_to.amount - already_refunded):
                raise ValidationError('Refund amount exceeds remaining refundable amount.')

        # Payment method validation (allow blank for unknown)
        valid_methods = {'CASH', 'CARD', 'UPI', 'BANK_TRANSFER', ''}
        if self.payment_method not in valid_methods:
            raise ValidationError('Invalid payment method.')

        # Reconciliation validation: payment type must align with linked period (if set)
        if self.period:
            if self.payment_type == 'GYM' and self.period.membership_type != 'Gym':
                raise ValidationError('GYM payment must be linked to a Gym membership period.')
            if self.payment_type == 'PP' and self.period.membership_type != 'Personal Programme':
                raise ValidationError('PP payment must be linked to a Personal Programme period.')
            # Date validation is optional - payment dates can be outside the membership period
            # This allows flexibility in recording payments while still linking them to a period for invoice purposes

    def save(self, *args, **kwargs):
        # Capture audit before changes (for updates)
        is_update = self.pk is not None
        before = None
        if is_update:
            old = type(self).objects.get(pk=self.pk)
            before = {
                'amount': str(old.amount),
                'rem_amount': str(old.rem_amount),
                'payment_method': old.payment_method,
                'payment_date': old.payment_date.isoformat() if old.payment_date else None,
                'payment_type': old.payment_type,
                'period_id': old.period_id,
                'refers_to_id': old.refers_to_id,
            }

        # Auto-attach to a matching period by type & date if period is not explicitly set
        if not self.period and self.member_id and self.payment_date and self.payment_type:
            mtype = 'Gym' if self.payment_type == 'GYM' else 'Personal Programme'
            match = (MemberMembership.objects
                     .filter(member_id=self.member_id,
                             membership_type=mtype,
                             start_date__lte=self.payment_date,
                             end_date__gte=self.payment_date)
                     .order_by('start_date')
                     .first())
            if match:
                self.period = match

        super().save(*args, **kwargs)

        # Write audit record
        try:
            after = {
                'amount': str(self.amount),
                'rem_amount': str(self.rem_amount),
                'payment_method': self.payment_method,
                'payment_date': self.payment_date.isoformat() if self.payment_date else None,
                'payment_type': self.payment_type,
                'period_id': self.period_id,
                'refers_to_id': self.refers_to_id,
            }
            PaymentAuditLog.objects.create(
                payment=self,
                change_type='update' if is_update else 'create',
                before=before,
                after=after,
            )
        except Exception:
            # Don't let audit logging failures prevent payment saving
            pass

# Create your models here.
class Member(models.Model):
    """Simplified member profile. Membership periods and payments are modeled separately."""
    reg_no = models.CharField(max_length=20, unique=True, null=False, blank=False, editable=False)
    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=15, null=True, blank=True, help_text='10-digit phone number')
    email = models.EmailField(max_length=255, null=True, blank=True)
    dob = models.DateField(null=True, blank=True, help_text='Date of Birth', verbose_name='Date of Birth')

    def __str__(self):
        return f"{self.reg_no} - {self.name}"

# Singleton Model for Backup Settings
class BackupSettings(models.Model):
    # Deprecated: Auto backup removed. Kept for migration reference only.
    class Meta:
        abstract = True

class MemberMembership(models.Model):
    PLAN_CHOICES = [
        ('1 Day', '1 Day'),
        ('Monthly', 'Monthly'),
        ('Quarterly', 'Quarterly'),
        ('Annual', 'Annual'),
        ('Custom', 'Custom'),
    ]
    MEMBERSHIP_TYPE_CHOICES = [
        ('Gym', 'Gym'),
        ('Personal Programme', 'Personal Programme'),
        # Add more types as needed
    ]
    PROGRAM_TYPE_CHOICES = [
        ('GP', 'General Programme'),
        ('PP', 'Personal Programme'),
    ]
    member = models.ForeignKey('Member', on_delete=models.CASCADE, related_name='memberships')
    membership_type = models.CharField(max_length=32, choices=MEMBERSHIP_TYPE_CHOICES)
    plan = models.CharField(max_length=50, choices=PLAN_CHOICES)
    program_type = models.CharField(max_length=2, choices=PROGRAM_TYPE_CHOICES, default='GP')
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    # Membership-level notes (operational)
    notes = models.TextField(blank=True, help_text="Optional notes about this membership period")
    
    # Suspension fields
    is_suspended = models.BooleanField(default=False, help_text="Whether this membership is currently suspended")
    suspension_start_date = models.DateField(null=True, blank=True, help_text="Date when suspension started")
    suspension_end_date = models.DateField(null=True, blank=True, help_text="Date when suspension ends (null for indefinite)")
    suspension_reason = models.TextField(blank=True, help_text="Reason for suspension")
    suspended_by = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='suspended_memberships', help_text="User who suspended this membership")
    suspended_at = models.DateTimeField(null=True, blank=True, help_text="When the suspension was applied")
    
    # Transfer fields
    transferred_to = models.ForeignKey('Member', null=True, blank=True, on_delete=models.SET_NULL, related_name='transferred_from_memberships', help_text="Member this membership was transferred to")
    transferred_from = models.ForeignKey('Member', null=True, blank=True, on_delete=models.SET_NULL, related_name='transferred_to_memberships', help_text="Member this membership was transferred from")
    transferred_at = models.DateTimeField(null=True, blank=True, help_text="When the transfer was performed")
    transferred_by = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='transferred_memberships', help_text="User who performed the transfer")
    

    def __str__(self):
        return f"{self.member.name} - {self.membership_type} ({self.plan}, {self.program_type})"

    # --- Centralized validation helpers ---
    @staticmethod
    def validate_date_range(start_date, end_date):
        """Ensure the provided date range is valid: start_date < end_date.

        Args:
            start_date: date object
            end_date: date object

        Returns:
            tuple[bool, str | None]: (is_valid, error_message)
        """
        if not start_date or not end_date:
            return False, "Both start date and end date are required."
        if end_date <= start_date:
            return False, f"End date ({end_date}) must be after start date ({start_date})."
        return True, None

    @staticmethod
    def find_same_type_overlap(member, membership_type, program_type, start_date, end_date, exclude_period_id=None):
        """Find an overlapping membership period of the same type for a member.

        BUSINESS RULES:
        ===============
        1. SAME TYPE OVERLAPS ARE NOT ALLOWED:
           - GP + GP: ❌ Cannot have overlapping General Program memberships
           - PP + PP: ❌ Cannot have overlapping Personal Program memberships
        
        2. CROSS TYPE OVERLAPS ARE ALLOWED:
           - GP + PP: ✅ Can have General Program and Personal Program simultaneously
           - PP + GP: ✅ Can have Personal Program and General Program simultaneously

        3. DATE VALIDATION:
           - start_date must be before end_date
           - All dates must be valid date objects

        Args:
            member: Member instance
            membership_type: str (e.g., 'Gym' or 'Personal Programme')
            program_type: str ('GP' or 'PP')
            start_date: date
            end_date: date
            exclude_period_id: Optional[int] to exclude a specific period (during edits)

        Returns:
            MemberMembership | None: The first conflicting period if any, otherwise None.
        """
        qs = member.memberships.filter(
            membership_type=membership_type,
            program_type=program_type,
            start_date__lte=end_date,
            end_date__gte=start_date,
        )
        if exclude_period_id:
            qs = qs.exclude(pk=exclude_period_id)
        return qs.order_by('start_date').first()

    @staticmethod
    def validate_membership_overlap(member, membership_type, program_type, start_date, end_date, exclude_period_id=None):
        """Validate dates and same-type overlap for a prospective membership period.

        This is the SINGLE SOURCE OF TRUTH for membership overlap validation.
        All views and forms should use this method instead of manual overlap checks.

        Args:
            member: Member instance
            membership_type: str (e.g., 'Gym' or 'Personal Programme')
            program_type: str ('GP' or 'PP')
            start_date: date
            end_date: date
            exclude_period_id: Optional[int] to exclude a specific period (during edits)

        Returns:
            tuple[bool, str | None]: (is_valid, error_message)
        """
        # Date range validation first
        ok, msg = MemberMembership.validate_date_range(start_date, end_date)
        if not ok:
            return False, msg

        conflict = MemberMembership.find_same_type_overlap(
            member=member,
            membership_type=membership_type,
            program_type=program_type,
            start_date=start_date,
            end_date=end_date,
            exclude_period_id=exclude_period_id,
        )
        if conflict:
            # Create specific error message with exact conflict details
            type_label = f"{membership_type} ({program_type})"
            conflict_days = (conflict.end_date - conflict.start_date).days + 1
            new_days = (end_date - start_date).days + 1
            
            return False, (
                f"❌ OVERLAP CONFLICT: Cannot create {type_label} membership "
                f"({start_date} to {end_date}, {new_days} days) because it overlaps with existing "
                f"{type_label} membership ({conflict.start_date} to {conflict.end_date}, {conflict_days} days). "
                f"Please choose a non-overlapping date range or extend the existing membership instead."
            )

        return True, None

    def get_status(self):
        """Get the current status of this membership."""
        from django.utils import timezone
        today = timezone.now().date()
        
        # Check transfer status first - if transferred, mark as Expired - Transferred
        if self.transferred_to is not None:
            return "Expired - Transferred"
        
        # Check suspension status
        # Normal status check with None-safe logic
        start = self.start_date
        end = self.end_date

        if start is None and end is None:
            return "Unknown"

        if start is not None and today < start:
            return "Upcoming"

        if end is not None:
            if end < today:
                return "Expired"
            # end >= today
            if (end - today).days <= 7:
                return "Expiring Soon"
            return "Active"

        # If there is no end date, treat status as Unknown instead of Active
        # so that views can show N/A / open-ended consistently.
        return "Unknown"

    def suspend(self, reason, suspension_end_date=None, suspended_by=None):
        """Suspend this membership.
        
        Args:
            reason: str - Reason for suspension
            suspension_end_date: date - When suspension ends (None for indefinite)
            suspended_by: User - Who is suspending
        """
        from django.utils import timezone
        
        self.is_suspended = True
        self.suspension_start_date = timezone.now().date()
        self.suspension_end_date = suspension_end_date
        self.suspension_reason = reason
        self.suspended_by = suspended_by
        self.suspended_at = timezone.now()
        self.save()

    def unsuspend(self, unsuspended_by=None):
        """Remove suspension from this membership.
        
        Args:
            unsuspended_by: User - Who is removing the suspension
        """
        from django.utils import timezone
        
        self.is_suspended = False
        self.suspension_start_date = None
        self.suspension_end_date = None
        self.suspension_reason = ""
        self.suspended_by = None
        self.suspended_at = None
        self.save()
    
    def save(self, *args, **kwargs):
        """Override save to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before save for updates
        before_data = None
        is_update = self.pk is not None
        
        if is_update:
            try:
                old_instance = MemberMembership.objects.get(pk=self.pk)
                before_data = {
                    'member_id': old_instance.member_id,
                    'membership_type': old_instance.membership_type,
                    'plan': old_instance.plan,
                    'program_type': old_instance.program_type,
                    'start_date': old_instance.start_date.isoformat() if old_instance.start_date else None,
                    'end_date': old_instance.end_date.isoformat() if old_instance.end_date else None,
                    'is_suspended': old_instance.is_suspended,
                    'suspension_reason': old_instance.suspension_reason,
                }
            except MemberMembership.DoesNotExist:
                pass
        
        # Save the instance
        super().save(*args, **kwargs)
        
        # Log the audit entry
        try:
            after_data = {
                'member_id': self.member_id,
                'membership_type': self.membership_type,
                'plan': self.plan,
                'program_type': self.program_type,
                'start_date': self.start_date.isoformat() if self.start_date else None,
                'end_date': self.end_date.isoformat() if self.end_date else None,
                'is_suspended': self.is_suspended,
                'suspension_reason': self.suspension_reason,
            }
            
            log_audit(
                model_name='MemberMembership',
                object_id=self.pk,
                action='UPDATE' if is_update else 'CREATE',
                before_data=before_data,
                after_data=after_data,
                reason='Membership period saved'
            )
        except Exception:
            # Don't let audit logging failures prevent saving
            pass
    
    def delete(self, *args, **kwargs):
        """Override delete to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before deletion
        before_data = {
            'member_id': self.member_id,
            'membership_type': self.membership_type,
            'plan': self.plan,
            'program_type': self.program_type,
            'start_date': self.start_date.isoformat() if self.start_date else None,
            'end_date': self.end_date.isoformat() if self.end_date else None,
            'is_suspended': self.is_suspended,
            'suspension_reason': self.suspension_reason,
        }
        
        # Log the audit entry
        try:
            log_audit(
                model_name='MemberMembership',
                object_id=self.pk,
                action='DELETE',
                before_data=before_data,
                after_data=None,
                reason='Membership period deleted'
            )
        except Exception:
            # Don't let audit logging failures prevent deletion
            pass
        
        # Delete the instance
        super().delete(*args, **kwargs)

    # --- Computed payment rollups (no membership amount stored) ---
    @property
    def total_paid(self):
        return self.payments.filter(refers_to__isnull=True).aggregate(total=models.Sum('amount'))['total'] or 0

    @property
    def total_refunded(self):
        return self.payments.filter(refers_to__isnull=False).aggregate(total=models.Sum('amount'))['total'] or 0

    @property
    def latest_success_rem_amount(self):
        latest = self.payments.filter(refers_to__isnull=True).order_by('-payment_date', '-pk').first()
        return latest.rem_amount if latest and latest.rem_amount is not None else 0

    @property
    def outstanding_amount(self):
        # Without a membership fee on the period, we reflect operator-entered snapshot
        # from the latest successful payment's rem_amount.
        return max(self.latest_success_rem_amount, 0)

    def get_status_badge(self):
        """Get the HTML badge for this membership's status."""
        from django.utils import timezone
        today = timezone.now().date()
        
        status = self.get_status()
        
        if status == "Active":
            if self.end_date is None:
                return '<span class="badge bg-success">Active</span>'
            days_remaining = (self.end_date - today).days
            if days_remaining <= 7:
                return f'<span class="badge bg-warning text-dark">Expiring Soon ({days_remaining} days)</span>'
            else:
                return '<span class="badge bg-success">Active</span>'
        elif status == "Expiring Soon":
            if self.end_date is None:
                return '<span class="badge bg-warning text-dark">Expiring Soon</span>'
            days_remaining = (self.end_date - today).days
            return f'<span class="badge bg-warning text-dark">Expiring Soon ({days_remaining} days)</span>'
        elif status == "Expired":
            if self.end_date is None:
                return '<span class="badge bg-danger">Expired</span>'
            days_ago = (today - self.end_date).days
            time_text = f"{days_ago} days ago" if days_ago > 0 else "Today"
            return f'<span class="badge bg-danger">Expired ({time_text})</span>'
        elif status == "Expired - Transferred":
            transferred_to_name = self.transferred_to.name if self.transferred_to else "Unknown"
            return f'<span class="badge bg-danger">Expired - Transferred</span>'
        elif status == "Upcoming":
            if self.start_date is None:
                return '<span class="badge bg-primary">Upcoming</span>'
            days_until = (self.start_date - today).days
            return f'<span class="badge bg-primary">Upcoming ({days_until} days)</span>'
        elif status == "Unknown":
            return '<span class="badge bg-secondary">Unknown</span>'
        return ''

class SMTPSettings(models.Model):
    email_host = models.CharField(
        max_length=100, 
        default='smtp.gmail.com',
        help_text="SMTP server hostname (e.g., smtp.gmail.com)"
    )
    email_port = models.PositiveIntegerField(
        default=587,
        help_text="SMTP server port (usually 587 for TLS, 465 for SSL)"
    )
    email_use_tls = models.BooleanField(
        default=True,
        help_text="Use TLS encryption for SMTP connection"
    )
    email_host_user = models.EmailField(
        max_length=255,
        help_text="Email address to send from"
    )
    email_host_password = models.CharField(
        max_length=255,
        help_text="Email password or app password"
    )
    admin_email = models.EmailField(
        max_length=255,
        help_text="Admin email to receive notifications and backups"
    )
    
    # Enforce singleton pattern
    def save(self, *args, **kwargs):
        self.pk = 1  # Ensure only one object with pk=1 exists
        super().save(*args, **kwargs)
        
        # Update Django's email settings dynamically
        from django.conf import settings
        settings.EMAIL_HOST = self.email_host
        settings.EMAIL_PORT = self.email_port
        settings.EMAIL_USE_TLS = self.email_use_tls
        settings.EMAIL_HOST_USER = self.email_host_user
        settings.EMAIL_HOST_PASSWORD = self.email_host_password
        settings.DEFAULT_FROM_EMAIL = self.email_host_user
        settings.ADMIN_EMAIL = self.admin_email

    @classmethod
    def load(cls):
        # Convenience method to get the singleton instance
        obj, created = cls.objects.get_or_create(
            pk=1,
            defaults={
                'email_host': 'smtp.gmail.com',
                'email_port': 587,
                'email_use_tls': True,
                'email_host_user': 'your_email@gmail.com',  # <-- consider loading from settings or env
                'email_host_password': 'your_app_password',
                'admin_email': 'admin_email@example.com',
            }
        )
        return obj

    def __str__(self):
        return "Email Settings"

class BackupEvent(models.Model):
    """Record of manual backup invocations."""
    sent_at = models.DateTimeField(default=timezone.now)
    initiated_by = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"Backup sent at {self.sent_at} by {self.initiated_by or 'system'}"


# --- Payment audit log ---
class PaymentAuditLog(models.Model):
    payment = models.ForeignKey(PaymentHistory, on_delete=models.CASCADE, related_name='audit_logs')
    change_type = models.CharField(max_length=16)  # create/update/delete/refund
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)
    changed_by = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ['-changed_at']


from django.db.models.signals import pre_delete
from django.dispatch import receiver


@receiver(pre_delete, sender=PaymentHistory)
def audit_payment_delete(sender, instance, **kwargs):
    try:
        PaymentAuditLog.objects.create(
            payment=instance,
            change_type='delete',
            before={
                'amount': str(instance.amount),
                'rem_amount': str(instance.rem_amount),
                'payment_date': instance.payment_date.isoformat() if instance.payment_date else None,
                'payment_type': instance.payment_type,
                'period_id': instance.period_id,
            },
            after=None,
        )
    except Exception:
        pass  # Avoid raising during deletes


# --- Universal Audit System ---
class AuditLog(models.Model):
    """Universal audit log for all model changes"""
    ACTION_CHOICES = [
        ('CREATE', 'Create'),
        ('UPDATE', 'Update'),
        ('DELETE', 'Delete'),
        ('VIEW', 'View'),
        ('LOGIN', 'Login'),
        ('LOGOUT', 'Logout'),
        ('SUSPEND', 'Suspend'),
        ('UNSUSPEND', 'Unsuspend'),
        ('REFUND', 'Refund'),
        ('EXPORT', 'Export'),
    ]
    
    model_name = models.CharField(max_length=100, help_text="Name of the model that was changed")
    object_id = models.CharField(max_length=100, help_text="ID of the object that was changed")
    action = models.CharField(max_length=20, choices=ACTION_CHOICES, help_text="Type of action performed")
    before_data = models.JSONField(null=True, blank=True, help_text="Data before the change")
    after_data = models.JSONField(null=True, blank=True, help_text="Data after the change")
    changed_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, help_text="User who made the change")
    changed_at = models.DateTimeField(auto_now_add=True, help_text="When the change occurred")
    ip_address = models.GenericIPAddressField(null=True, blank=True, help_text="IP address of the user")
    user_agent = models.TextField(blank=True, help_text="User agent string")
    reason = models.TextField(blank=True, help_text="Optional reason for the change")
    session_key = models.CharField(max_length=100, blank=True, help_text="Session key for tracking")
    
    class Meta:
        ordering = ['-changed_at']
        indexes = [
            models.Index(fields=['model_name', 'object_id']),
            models.Index(fields=['changed_by', 'changed_at']),
            models.Index(fields=['action', 'changed_at']),
        ]
    
    def __str__(self):
        return f"{self.action} {self.model_name} #{self.object_id} by {self.changed_by} at {self.changed_at}"


class ActivityLog(models.Model):
    """User activity logging for detailed tracking"""
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, help_text="User who performed the activity")
    action = models.CharField(max_length=100, help_text="Description of the action")
    description = models.TextField(help_text="Detailed description of the activity")
    ip_address = models.GenericIPAddressField(null=True, blank=True, help_text="IP address of the user")
    user_agent = models.TextField(blank=True, help_text="User agent string")
    timestamp = models.DateTimeField(auto_now_add=True, help_text="When the activity occurred")
    session_key = models.CharField(max_length=100, blank=True, help_text="Session key for tracking")
    additional_data = models.JSONField(null=True, blank=True, help_text="Additional context data")
    
    class Meta:
        ordering = ['-timestamp']
        indexes = [
            models.Index(fields=['user', 'timestamp']),
            models.Index(fields=['action', 'timestamp']),
        ]
    
    def __str__(self):
        return f"{self.user.username}: {self.action} at {self.timestamp}"


# --- Role-Based Access Control ---
class Role(models.Model):
    """User roles with specific permissions"""
    name = models.CharField(max_length=50, unique=True, help_text="Name of the role")
    description = models.TextField(help_text="Description of the role")
    permissions = models.JSONField(default=dict, help_text="Permission matrix for this role")
    is_active = models.BooleanField(default=True, help_text="Whether this role is active")
    created_at = models.DateTimeField(auto_now_add=True, help_text="When the role was created")
    created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, related_name='created_roles', help_text="User who created this role")
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return self.name
    
    def save(self, *args, **kwargs):
        """Override save to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before save for updates
        before_data = None
        is_update = self.pk is not None
        
        if is_update:
            try:
                old_instance = Role.objects.get(pk=self.pk)
                before_data = {
                    'name': old_instance.name,
                    'description': old_instance.description,
                    'permissions': old_instance.permissions,
                    'is_active': old_instance.is_active,
                }
            except Role.DoesNotExist:
                pass
        
        # Save the instance
        super().save(*args, **kwargs)
        
        # Log the audit entry
        try:
            after_data = {
                'name': self.name,
                'description': self.description,
                'permissions': self.permissions,
                'is_active': self.is_active,
            }
            
            log_audit(
                model_name='Role',
                object_id=self.pk,
                action='UPDATE' if is_update else 'CREATE',
                before_data=before_data,
                after_data=after_data,
                reason='Role saved'
            )
        except Exception:
            # Don't let audit logging failures prevent saving
            pass
    
    def delete(self, *args, **kwargs):
        """Override delete to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before deletion
        before_data = {
            'name': self.name,
            'description': self.description,
            'permissions': self.permissions,
            'is_active': self.is_active,
        }
        
        # Log the audit entry
        try:
            log_audit(
                model_name='Role',
                object_id=self.pk,
                action='DELETE',
                before_data=before_data,
                after_data=None,
                reason='Role deleted'
            )
        except Exception:
            # Don't let audit logging failures prevent deletion
            pass
        
        # Delete the instance
        super().delete(*args, **kwargs)


class UserRole(models.Model):
    """User-role assignments"""
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, help_text="User assigned to this role")
    role = models.ForeignKey(Role, on_delete=models.CASCADE, help_text="Role assigned to the user")
    assigned_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, related_name='role_assignments', help_text="User who assigned this role")
    assigned_at = models.DateTimeField(auto_now_add=True, help_text="When the role was assigned")
    is_active = models.BooleanField(default=True, help_text="Whether this role assignment is active")
    expires_at = models.DateTimeField(null=True, blank=True, help_text="When this role assignment expires")
    
    class Meta:
        unique_together = ['user', 'role']
        ordering = ['-assigned_at']
    
    def __str__(self):
        return f"{self.user.username} - {self.role.name}"
    
    def save(self, *args, **kwargs):
        """Override save to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before save for updates
        before_data = None
        is_update = self.pk is not None
        
        if is_update:
            try:
                old_instance = UserRole.objects.get(pk=self.pk)
                before_data = {
                    'user_id': old_instance.user_id,
                    'role_id': old_instance.role_id,
                    'is_active': old_instance.is_active,
                    'expires_at': old_instance.expires_at.isoformat() if old_instance.expires_at else None,
                }
            except UserRole.DoesNotExist:
                pass
        
        # Save the instance
        super().save(*args, **kwargs)
        
        # Log the audit entry
        try:
            after_data = {
                'user_id': self.user_id,
                'role_id': self.role_id,
                'is_active': self.is_active,
                'expires_at': self.expires_at.isoformat() if self.expires_at else None,
            }
            
            log_audit(
                model_name='UserRole',
                object_id=self.pk,
                action='UPDATE' if is_update else 'CREATE',
                before_data=before_data,
                after_data=after_data,
                reason='User role assignment saved'
            )
        except Exception:
            # Don't let audit logging failures prevent saving
            pass
    
    def delete(self, *args, **kwargs):
        """Override delete to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before deletion
        before_data = {
            'user_id': self.user_id,
            'role_id': self.role_id,
            'is_active': self.is_active,
            'expires_at': self.expires_at.isoformat() if self.expires_at else None,
        }
        
        # Log the audit entry
        try:
            log_audit(
                model_name='UserRole',
                object_id=self.pk,
                action='DELETE',
                before_data=before_data,
                after_data=None,
                reason='User role assignment deleted'
            )
        except Exception:
            # Don't let audit logging failures prevent deletion
            pass
        
        # Delete the instance
        super().delete(*args, **kwargs)


class PermissionMatrix(models.Model):
    """Granular permission control for roles"""
    role = models.ForeignKey(Role, on_delete=models.CASCADE, help_text="Role these permissions apply to")
    model_name = models.CharField(max_length=100, help_text="Model these permissions apply to")
    can_view = models.BooleanField(default=False, help_text="Can view objects of this model")
    can_add = models.BooleanField(default=False, help_text="Can add objects of this model")
    can_change = models.BooleanField(default=False, help_text="Can change objects of this model")
    can_delete = models.BooleanField(default=False, help_text="Can delete objects of this model")
    can_export = models.BooleanField(default=False, help_text="Can export data of this model")
    can_audit = models.BooleanField(default=False, help_text="Can view audit logs for this model")
    field_permissions = models.JSONField(default=dict, help_text="Field-level permissions")
    created_at = models.DateTimeField(auto_now_add=True, help_text="When these permissions were created")
    
    class Meta:
        unique_together = ['role', 'model_name']
        ordering = ['role', 'model_name']
    
    def __str__(self):
        return f"{self.role.name} - {self.model_name}"
    
    def save(self, *args, **kwargs):
        """Override save to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before save for updates
        before_data = None
        is_update = self.pk is not None
        
        if is_update:
            try:
                old_instance = PermissionMatrix.objects.get(pk=self.pk)
                before_data = {
                    'role_id': old_instance.role_id,
                    'model_name': old_instance.model_name,
                    'can_view': old_instance.can_view,
                    'can_add': old_instance.can_add,
                    'can_change': old_instance.can_change,
                    'can_delete': old_instance.can_delete,
                    'can_export': old_instance.can_export,
                    'can_audit': old_instance.can_audit,
                    'field_permissions': old_instance.field_permissions,
                }
            except PermissionMatrix.DoesNotExist:
                pass
        
        # Save the instance
        super().save(*args, **kwargs)
        
        # Log the audit entry
        try:
            after_data = {
                'role_id': self.role_id,
                'model_name': self.model_name,
                'can_view': self.can_view,
                'can_add': self.can_add,
                'can_change': self.can_change,
                'can_delete': self.can_delete,
                'can_export': self.can_export,
                'can_audit': self.can_audit,
                'field_permissions': self.field_permissions,
            }
            
            log_audit(
                model_name='PermissionMatrix',
                object_id=self.pk,
                action='UPDATE' if is_update else 'CREATE',
                before_data=before_data,
                after_data=after_data,
                reason='Permission matrix saved'
            )
        except Exception:
            # Don't let audit logging failures prevent saving
            pass
    
    def delete(self, *args, **kwargs):
        """Override delete to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before deletion
        before_data = {
            'role_id': self.role_id,
            'model_name': self.model_name,
            'can_view': self.can_view,
            'can_add': self.can_add,
            'can_change': self.can_change,
            'can_delete': self.can_delete,
            'can_export': self.can_export,
            'can_audit': self.can_audit,
            'field_permissions': self.field_permissions,
        }
        
        # Log the audit entry
        try:
            log_audit(
                model_name='PermissionMatrix',
                object_id=self.pk,
                action='DELETE',
                before_data=before_data,
                after_data=None,
                reason='Permission matrix deleted'
            )
        except Exception:
            # Don't let audit logging failures prevent deletion
            pass
        
        # Delete the instance
        super().delete(*args, **kwargs)
