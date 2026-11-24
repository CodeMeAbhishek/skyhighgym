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
    invoice_number = models.CharField(
        max_length=100,
        blank=True,
        default='',
        db_index=True,
        help_text='Sequential tax invoice / receipt number when issued',
    )
    cgst_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, default=None)
    sgst_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, default=None)

    # Optional link for refunds to reference the original successful payment
    refers_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='refunds')

    def __str__(self):
        return f"{self.member.name} - Payment on {self.payment_date} ({self.get_payment_type_display()})"

    class Meta:
        ordering = ['-payment_date']
        verbose_name_plural = "Payment histories"
        indexes = [
            models.Index(fields=['member', 'payment_date'], name='ph_member_date_idx'),
            models.Index(fields=['member', 'payment_type', 'payment_date'], name='ph_member_type_date_idx'),
        ]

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
            try:
                old = type(self).objects.get(pk=self.pk)
            except type(self).DoesNotExist:
                # Explicit PK on a new row (e.g. Excel restore)
                is_update = False
                old = None
            if old is not None:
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
    GENDER_MALE = 'male'
    GENDER_FEMALE = 'female'
    GENDER_OTHER = 'other'
    GENDER_PREFER_NOT = 'prefer_not'
    GENDER_CHOICES = [
        (GENDER_MALE, 'Male'),
        (GENDER_FEMALE, 'Female'),
        (GENDER_OTHER, 'Other'),
        (GENDER_PREFER_NOT, 'Prefer not to say'),
    ]

    reg_no = models.CharField(max_length=20, unique=True, null=False, blank=False, editable=False)
    name = models.CharField(max_length=100)
    phone = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text='E.164 phone (+91XXXXXXXXXX). Terminal PIN is stored separately via DeviceUserMapping.',
    )
    email = models.EmailField(max_length=255, null=True, blank=True)
    email_verified = models.BooleanField(
        default=False,
        help_text='True when the member email was confirmed via OTP (when that feature is enabled).',
    )
    email_verified_at = models.DateTimeField(null=True, blank=True)
    gender = models.CharField(
        max_length=16,
        choices=GENDER_CHOICES,
        null=True,
        blank=True,
        help_text='Optional member gender',
        verbose_name='Gender',
    )
    dob = models.DateField(null=True, blank=True, help_text='Date of Birth', verbose_name='Date of Birth')
    aadhaar_number = models.CharField(
        max_length=12,
        null=True,
        blank=True,
        help_text='12-digit Aadhaar number',
        verbose_name='Aadhaar Number',
    )
    referred_by = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='referrals',
        help_text='Existing member who referred this person to the gym',
    )
    photo = models.ImageField(
        upload_to='members/photos/',
        null=True,
        blank=True,
        help_text='Deprecated — unused. Photos are stored on Cloudinary only.',
    )
    photo_cloudinary_id = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text='Cloudinary public_id (source of truth for member photo)',
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['phone'],
                condition=models.Q(phone__isnull=False) & ~models.Q(phone=''),
                name='uniq_member_phone_nonempty',
            ),
        ]

    def __str__(self):
        return f"{self.reg_no} - {self.name}"

    @property
    def photo_url(self):
        """Signed Cloudinary URL for UI, or None."""
        from members.utils.member_photos import member_photo_display_url
        return member_photo_display_url(self)

    @property
    def has_photo(self):
        return bool((self.photo_cloudinary_id or '').strip())

    @property
    def terminal_pin(self):
        """10-digit eSSL User ID derived from phone, or None."""
        from members.utils.phone import terminal_pin as to_terminal_pin
        try:
            return to_terminal_pin(self.phone)
        except ValueError:
            return None


# Singleton Model for Backup Settings
class BackupSettings(models.Model):
    # Deprecated: Auto backup removed. Kept for migration reference only.
    class Meta:
        abstract = True


class Device(models.Model):
    """Registered biometric / attendance terminal (single-gym)."""

    serial_number = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=100, blank=True, default='')
    model = models.CharField(max_length=100, blank=True, default='')
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name', 'serial_number']
        verbose_name = 'Device'
        verbose_name_plural = 'Devices'

    def __str__(self):
        label = (self.name or '').strip() or self.serial_number
        return f'{label} ({self.serial_number})'


class DeviceUserMapping(models.Model):
    """Explicit terminal PIN ↔ member link (PIN is usually the 10-digit mobile)."""

    SOURCE_MIGRATION = 'MIGRATION'
    SOURCE_REGISTRATION = 'REGISTRATION'
    SOURCE_MANUAL_LINK = 'MANUAL_LINK'
    SOURCE_CHOICES = [
        (SOURCE_MIGRATION, 'Migration'),
        (SOURCE_REGISTRATION, 'Registration'),
        (SOURCE_MANUAL_LINK, 'Manual link'),
    ]

    device = models.ForeignKey(
        Device,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='user_mappings',
    )
    member = models.ForeignKey(
        Member,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='device_mappings',
    )
    device_user_id = models.CharField(
        max_length=50,
        db_index=True,
        help_text='Numeric terminal User ID / PIN (typically 10-digit phone)',
    )
    mapping_source = models.CharField(
        max_length=32,
        choices=SOURCE_CHOICES,
        default=SOURCE_MIGRATION,
    )
    is_active = models.BooleanField(default=True)
    linked_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='device_user_mappings',
    )
    linked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']
        verbose_name = 'Device user mapping'
        verbose_name_plural = 'Device user mappings'
        constraints = [
            models.UniqueConstraint(
                fields=['device', 'device_user_id'],
                condition=models.Q(device__isnull=False),
                name='uniq_device_user_id_per_device',
            ),
            models.UniqueConstraint(
                fields=['device_user_id'],
                condition=models.Q(is_active=True),
                name='uniq_active_device_user_id',
            ),
        ]
        indexes = [
            models.Index(fields=['member', 'is_active'], name='dum_member_active_idx'),
        ]

    def __str__(self):
        who = self.member.reg_no if self.member_id else 'unlinked'
        return f'{self.device_user_id} → {who}'

class MembershipPackage(models.Model):
    """Configurable sellable membership package (single-gym)."""

    CATEGORY_GENERAL = 'GENERAL_TRAINING'
    CATEGORY_PT = 'PT'
    CATEGORY_COMPLETE = 'COMPLETE_FITNESS'
    CATEGORY_GROUP = 'GROUP_EX'
    CATEGORY_CHOICES = [
        (CATEGORY_GENERAL, 'General Training'),
        (CATEGORY_PT, 'Personal Training'),
        (CATEGORY_COMPLETE, 'Complete Fitness'),
        (CATEGORY_GROUP, 'Group Exercise'),
    ]
    UNIT_DAYS = 'DAYS'
    UNIT_WEEKS = 'WEEKS'
    UNIT_MONTHS = 'MONTHS'
    UNIT_CHOICES = [
        (UNIT_DAYS, 'Days'),
        (UNIT_WEEKS, 'Weeks'),
        (UNIT_MONTHS, 'Months'),
    ]

    name = models.CharField(max_length=100)
    category = models.CharField(
        max_length=32,
        choices=CATEGORY_CHOICES,
        default=CATEGORY_GENERAL,
    )
    duration_value = models.PositiveIntegerField(default=1)
    duration_unit = models.CharField(
        max_length=16,
        choices=UNIT_CHOICES,
        default=UNIT_MONTHS,
    )
    session_limit = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text='Optional session cap (null = unlimited)',
    )
    rack_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='List / MRP price before discounts',
    )
    base_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Default sell price used when creating a sale',
    )
    tax_rate_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=18.00,
        help_text='GST % applied on taxable amount (split CGST/SGST later)',
    )
    program_type = models.CharField(
        max_length=2,
        choices=[('GP', 'General Programme'), ('PP', 'Personal Programme')],
        default='GP',
        help_text='Which programme this package belongs to by default',
    )
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'name']
        verbose_name = 'Membership package'
        verbose_name_plural = 'Membership packages'

    def __str__(self):
        return f'{self.name} ({self.get_duration_display_label()})'

    def get_duration_display_label(self) -> str:
        unit = (self.duration_unit or self.UNIT_MONTHS).lower()
        return f'{self.duration_value} {unit}'

    def legacy_plan_label(self) -> str:
        """Map package duration onto historic MemberMembership.plan choices."""
        if self.duration_unit == self.UNIT_DAYS and self.duration_value == 1:
            return '1 Day'
        if self.duration_unit == self.UNIT_MONTHS and self.duration_value == 1:
            return 'Monthly'
        if self.duration_unit == self.UNIT_MONTHS and self.duration_value == 3:
            return 'Quarterly'
        if self.duration_unit == self.UNIT_MONTHS and self.duration_value == 12:
            return 'Annual'
        if self.duration_unit == self.UNIT_WEEKS and self.duration_value == 4:
            return 'Monthly'
        return 'Custom'

    def compute_end_date(self, start_date, add_on_days: int = 0):
        """Return end_date from start_date using package duration (+ optional add-on days)."""
        from datetime import timedelta
        from dateutil.relativedelta import relativedelta

        if not start_date:
            return None
        if self.duration_unit == self.UNIT_DAYS:
            end = start_date + timedelta(days=self.duration_value)
        elif self.duration_unit == self.UNIT_WEEKS:
            end = start_date + timedelta(weeks=self.duration_value)
        else:
            end = start_date + relativedelta(months=self.duration_value)
        if add_on_days:
            end = end + timedelta(days=int(add_on_days))
        return end

    def tax_split(self, amount):
        """Return (cgst, sgst) for a taxable amount using package tax rate."""
        from decimal import Decimal, ROUND_HALF_UP

        amt = Decimal(str(amount or 0))
        rate = Decimal(str(self.tax_rate_percent or 0))
        if amt <= 0 or rate <= 0:
            zero = Decimal('0.00')
            return zero, zero
        # Inclusive GST split equally into CGST/SGST
        tax_total = (amt - (amt / (Decimal('1') + (rate / Decimal('100'))))).quantize(
            Decimal('0.01'), rounding=ROUND_HALF_UP
        )
        half = (tax_total / Decimal('2')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return half, (tax_total - half)


class MemberMembership(models.Model):
    """Subscription / membership period ledger (historic rows are never deleted on renew)."""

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
    STATUS_ACTIVE = 'ACTIVE'
    STATUS_EXPIRED = 'EXPIRED'
    STATUS_FROZEN = 'FROZEN'
    STATUS_TRANSFERRED = 'TRANSFERRED'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_EXPIRED, 'Expired'),
        (STATUS_FROZEN, 'Frozen'),
        (STATUS_TRANSFERRED, 'Transferred'),
    ]
    member = models.ForeignKey('Member', on_delete=models.CASCADE, related_name='memberships')
    package = models.ForeignKey(
        MembershipPackage,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='subscriptions',
        help_text='Configurable package this period was sold from (null for legacy rows)',
    )
    membership_type = models.CharField(max_length=32, choices=MEMBERSHIP_TYPE_CHOICES)
    plan = models.CharField(max_length=50, choices=PLAN_CHOICES)
    program_type = models.CharField(max_length=2, choices=PROGRAM_TYPE_CHOICES, default='GP')
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    add_on_days = models.PositiveIntegerField(
        default=0,
        help_text='Extra days added on top of the package duration',
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_ACTIVE,
        db_index=True,
    )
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
    assigned_trainer = models.ForeignKey(
        'Employee',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='assigned_memberships',
        help_text='Trainer assigned to this membership period (optional)',
    )

    class Meta:
        indexes = [
            models.Index(fields=['member', 'end_date'], name='mm_member_end_idx'),
            models.Index(
                fields=['membership_type', 'program_type', 'end_date'],
                name='mm_type_prog_end_idx',
            ),
            models.Index(fields=['end_date'], name='mm_end_date_idx'),
            models.Index(fields=['status', 'end_date'], name='mm_status_end_idx'),
        ]

    def __str__(self):
        pkg = f', {self.package.name}' if self.package_id else ''
        return f"{self.member.name} - {self.membership_type} ({self.plan}{pkg}, {self.program_type})"

    def refresh_status(self, on_date=None, save=True):
        """Derive status from transfer / freeze / dates (does not delete history)."""
        from django.utils import timezone as dj_tz

        on_date = on_date or dj_tz.localdate()
        if self.transferred_to_id:
            new_status = self.STATUS_TRANSFERRED
        elif self.is_suspended:
            new_status = self.STATUS_FROZEN
        elif self.end_date and self.end_date < on_date:
            new_status = self.STATUS_EXPIRED
        else:
            new_status = self.STATUS_ACTIVE
        if self.status != new_status:
            self.status = new_status
            if save and self.pk:
                self.save(update_fields=['status'])
        return self.status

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
    """Client invoice SMTP only. System OTP/alerts/backups use EMAIL_* from .env."""
    email_host = models.CharField(
        max_length=100, 
        default='smtp.gmail.com',
        help_text="Client SMTP server for invoice emails (e.g., smtp.gmail.com)"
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
        help_text="Client email address used to send invoices"
    )
    email_host_password = models.CharField(
        max_length=255,
        help_text="Client email password or app password"
    )
    admin_email = models.EmailField(
        max_length=255,
        help_text="Admin email to receive notifications and backups"
    )
    
    # Enforce singleton pattern
    def save(self, *args, **kwargs):
        self.pk = 1  # Ensure only one object with pk=1 exists
        super().save(*args, **kwargs)

        # Update CLIENT invoice SMTP only (system OTP/alert SMTP stays on EMAIL_*)
        from django.conf import settings
        settings.CLIENT_EMAIL_HOST = self.email_host
        settings.CLIENT_EMAIL_PORT = self.email_port
        settings.CLIENT_EMAIL_USE_TLS = self.email_use_tls
        settings.CLIENT_EMAIL_HOST_USER = self.email_host_user
        settings.CLIENT_EMAIL_HOST_PASSWORD = self.email_host_password
        settings.CLIENT_DEFAULT_FROM_EMAIL = self.email_host_user
        if self.admin_email:
            settings.ADMIN_EMAIL = self.admin_email

    @classmethod
    def load(cls):
        # Convenience method to get the singleton instance
        from django.conf import settings as django_settings
        obj, created = cls.objects.get_or_create(
            pk=1,
            defaults={
                'email_host': getattr(django_settings, 'CLIENT_EMAIL_HOST', 'smtp.gmail.com'),
                'email_port': getattr(django_settings, 'CLIENT_EMAIL_PORT', 587),
                'email_use_tls': getattr(django_settings, 'CLIENT_EMAIL_USE_TLS', True),
                'email_host_user': getattr(django_settings, 'CLIENT_EMAIL_HOST_USER', '') or 'your_email@gmail.com',
                'email_host_password': getattr(django_settings, 'CLIENT_EMAIL_HOST_PASSWORD', '') or '',
                'admin_email': getattr(django_settings, 'ADMIN_EMAIL', '') or 'admin@example.com',
            }
        )
        return obj

    def __str__(self):
        return "Email Settings"


class SecuritySettings(models.Model):
    """Singleton gym-wide security / verification options."""
    member_email_otp_enabled = models.BooleanField(
        default=False,
        help_text=(
            'When enabled, staff must confirm a member email with a code '
            'sent to that address before it can be saved. Basic look-valid '
            'checks always run regardless of this setting.'
        ),
    )
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return "Security Settings"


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


class WhatsAppReminderLog(models.Model):
    """One automated WhatsApp expiry reminder per membership per stage (30 / 15 / 0)."""
    STAGE_30 = '30'
    STAGE_15 = '15'
    STAGE_0 = '0'
    STAGE_CHOICES = (
        (STAGE_30, '30 days before'),
        (STAGE_15, '15 days before'),
        (STAGE_0, 'On expiry day'),
    )

    member = models.ForeignKey(
        Member, on_delete=models.CASCADE, related_name='whatsapp_reminders'
    )
    membership = models.ForeignKey(
        MemberMembership, on_delete=models.CASCADE, related_name='whatsapp_reminders'
    )
    stage = models.CharField(max_length=8, choices=STAGE_CHOICES)
    message_id = models.CharField(max_length=128, blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']
        constraints = [
            models.UniqueConstraint(
                fields=['membership', 'stage'],
                name='uniq_wa_reminder_membership_stage',
            ),
        ]
        indexes = [
            models.Index(fields=['sent_at']),
            models.Index(fields=['stage', 'sent_at']),
        ]

    def __str__(self):
        return f'WA {self.stage}d → {self.member_id} / membership {self.membership_id}'


class WhatsAppBirthdayLog(models.Model):
    """One automated birthday WhatsApp per member per calendar year."""

    member = models.ForeignKey(
        Member, on_delete=models.CASCADE, related_name='whatsapp_birthdays'
    )
    year = models.PositiveIntegerField()
    message_id = models.CharField(max_length=128, blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']
        constraints = [
            models.UniqueConstraint(
                fields=['member', 'year'],
                name='uniq_wa_birthday_member_year',
            ),
        ]
        indexes = [
            models.Index(fields=['year', 'sent_at']),
        ]

    def __str__(self):
        return f'WA birthday {self.year} → {self.member_id}'


class WhatsAppDailyJobState(models.Model):
    """Singleton: last successful desk WhatsApp daily job (expiry + birthday)."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    last_run_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'WhatsApp daily job state'
        verbose_name_plural = 'WhatsApp daily job state'

    def __str__(self):
        return f'WhatsApp daily job (last={self.last_run_at})'


# --- Staff / trainers (Phase 5) ---
class Employee(models.Model):
    """Gym staff roster (single-gym). Job title is separate from login Access Levels."""

    JOB_TRAINER = 'trainer'
    JOB_FRONT_DESK = 'front_desk'
    JOB_MANAGER = 'manager'
    JOB_HOUSEKEEPING = 'housekeeping'
    JOB_OTHER = 'other'
    JOB_ROLE_CHOICES = [
        (JOB_TRAINER, 'Trainer'),
        (JOB_FRONT_DESK, 'Front desk'),
        (JOB_MANAGER, 'Manager'),
        (JOB_HOUSEKEEPING, 'Housekeeping'),
        (JOB_OTHER, 'Other'),
    ]

    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    job_role = models.CharField(max_length=32, choices=JOB_ROLE_CHOICES, default=JOB_TRAINER, db_index=True)
    activities = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text='Optional specialties, e.g. PT, Yoga, Zumba',
    )
    is_active = models.BooleanField(default=True, db_index=True)
    user = models.OneToOneField(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='employee_profile',
        help_text='Optional login account for this employee',
    )
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'Employee'
        verbose_name_plural = 'Employees'
        indexes = [
            models.Index(fields=['job_role', 'is_active'], name='emp_role_active_idx'),
        ]

    def __str__(self):
        return f'{self.name} ({self.get_job_role_display()})'

    @property
    def is_trainer(self) -> bool:
        return self.job_role == self.JOB_TRAINER and self.is_active


class StaffShift(models.Model):
    """Manual staff shift / timesheet row (clock-in / clock-out)."""

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='shifts',
    )
    work_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True, default='')
    recorded_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='recorded_staff_shifts',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-work_date', '-start_time']
        verbose_name = 'Staff shift'
        verbose_name_plural = 'Staff shifts'
        indexes = [
            models.Index(fields=['employee', 'work_date'], name='staff_shift_emp_date_idx'),
        ]

    def __str__(self):
        return f'{self.employee.name} {self.work_date} {self.start_time}'

    @property
    def duration_minutes(self):
        if not self.end_time:
            return None
        from datetime import datetime, timedelta

        start = datetime.combine(self.work_date, self.start_time)
        end = datetime.combine(self.work_date, self.end_time)
        if end < start:
            end += timedelta(days=1)
        return int((end - start).total_seconds() // 60)

    @property
    def duration_label(self) -> str:
        minutes = self.duration_minutes
        if minutes is None:
            return 'Open'
        hours, mins = divmod(minutes, 60)
        if hours and mins:
            return f'{hours}h {mins}m'
        if hours:
            return f'{hours}h'
        return f'{mins}m'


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


class UserProfile(models.Model):
    """Per-user account metadata for white-label first-time setup and notifications."""
    ACCOUNT_ADMIN = 'admin'
    ACCOUNT_STAFF = 'staff'
    ACCOUNT_DEVELOPER = 'developer'
    ACCOUNT_TYPE_CHOICES = [
        (ACCOUNT_ADMIN, 'Admin'),
        (ACCOUNT_STAFF, 'Staff'),
        (ACCOUNT_DEVELOPER, 'Developer'),
    ]

    user = models.OneToOneField(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='profile',
    )
    account_type = models.CharField(max_length=20, choices=ACCOUNT_TYPE_CHOICES)
    credentials_configured = models.BooleanField(
        default=False,
        help_text='False until the user completes first-time username/password setup',
    )
    skip_login_notifications = models.BooleanField(
        default=False,
        help_text='If True, login/logout alert emails are not sent for this user',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['account_type', 'user__username']

    def __str__(self):
        return f'{self.user.username} ({self.account_type})'


class MemberBodyProfile(models.Model):
    """Latest body measurements and fitness goals for plan generation."""
    SEX_MALE = 'male'
    SEX_FEMALE = 'female'
    SEX_CHOICES = [
        (SEX_MALE, 'Male'),
        (SEX_FEMALE, 'Female'),
    ]
    GOAL_FAT_LOSS = 'fat_loss'
    GOAL_MAINTAIN = 'maintain'
    GOAL_MUSCLE = 'muscle_gain'
    GOAL_CHOICES = [
        (GOAL_FAT_LOSS, 'Fat loss'),
        (GOAL_MAINTAIN, 'Maintain'),
        (GOAL_MUSCLE, 'Muscle gain'),
    ]
    ACTIVITY_CHOICES = [
        (1, 'Sedentary (little/no exercise)'),
        (2, 'Light (1–3 days/week)'),
        (3, 'Moderate (3–5 days/week)'),
        (4, 'Active (6–7 days/week)'),
        (5, 'Very active (hard exercise / physical job)'),
    ]
    EQUIPMENT_GYM = 'gym'
    EQUIPMENT_HOME = 'home'
    EQUIPMENT_BODYWEIGHT = 'bodyweight'
    EQUIPMENT_CHOICES = [
        (EQUIPMENT_GYM, 'Full gym'),
        (EQUIPMENT_HOME, 'Home gym'),
        (EQUIPMENT_BODYWEIGHT, 'Bodyweight only'),
    ]
    DIET_VEG = 'veg'
    DIET_NON_VEG = 'non_veg'
    DIET_EGG = 'egg'
    DIET_CHOICES = [
        (DIET_VEG, 'Vegetarian'),
        (DIET_NON_VEG, 'Non-vegetarian'),
        (DIET_EGG, 'Eggetarian'),
    ]

    member = models.OneToOneField(
        Member,
        on_delete=models.CASCADE,
        related_name='body_profile',
    )
    age = models.PositiveSmallIntegerField()
    sex = models.CharField(max_length=10, choices=SEX_CHOICES)
    height_cm = models.DecimalField(max_digits=5, decimal_places=1)
    weight_kg = models.DecimalField(max_digits=5, decimal_places=1)
    goal = models.CharField(max_length=20, choices=GOAL_CHOICES)
    activity_level = models.PositiveSmallIntegerField(choices=ACTIVITY_CHOICES, default=3)
    workouts_per_week = models.PositiveSmallIntegerField(default=4)
    equipment = models.CharField(max_length=20, choices=EQUIPMENT_CHOICES, default=EQUIPMENT_GYM)
    diet_preference = models.CharField(max_length=20, choices=DIET_CHOICES, default=DIET_NON_VEG)
    injuries_notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Member body profile'
        verbose_name_plural = 'Member body profiles'

    def __str__(self):
        return f'Body profile: {self.member.name}'


class MemberPlan(models.Model):
    """Saved AI-assisted workout + diet plan for a member."""
    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='plans',
    )
    body_snapshot = models.JSONField(
        default=dict,
        help_text='Copy of body inputs used when this plan was generated',
    )
    health_targets = models.JSONField(
        default=dict,
        help_text='BMR, TDEE, calories, macros and formula metadata',
    )
    plan_json = models.JSONField(
        default=dict,
        help_text='Structured workout + diet plan content',
    )
    calories = models.PositiveIntegerField(null=True, blank=True)
    protein_g = models.PositiveIntegerField(null=True, blank=True)
    carbs_g = models.PositiveIntegerField(null=True, blank=True)
    fat_g = models.PositiveIntegerField(null=True, blank=True)
    groq_model = models.CharField(max_length=80, blank=True)
    created_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_member_plans',
    )
    emailed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Member plan'
        verbose_name_plural = 'Member plans'
        permissions = [
            ('plan_generate', 'Can generate member plans'),
            ('plan_email', 'Can email member plans'),
        ]

    def __str__(self):
        return f'Plan for {self.member.name} ({self.created_at:%Y-%m-%d})'


class MemberReferralReward(models.Model):
    """Tracks +1 month referral bonus applied (or skipped) when a new member joins."""

    STATUS_APPLIED = 'applied'
    STATUS_SKIPPED = 'skipped_no_active'
    STATUS_SKIPPED_SHORT = 'skipped_short_term'
    STATUS_CHOICES = [
        (STATUS_APPLIED, 'Applied'),
        (STATUS_SKIPPED, 'Skipped — no active membership'),
        (STATUS_SKIPPED_SHORT, 'Skipped — referred membership under 12 months'),
    ]

    referred_member = models.OneToOneField(
        Member,
        on_delete=models.CASCADE,
        related_name='referral_reward',
    )
    referrer = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='referral_rewards_given',
    )
    status = models.CharField(max_length=32, choices=STATUS_CHOICES)
    extensions = models.JSONField(
        default=list,
        blank=True,
        help_text='List of {membership_id, program_type, old_end, new_end}',
    )
    notes = models.TextField(blank=True)
    applied_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='applied_referral_rewards',
    )
    applied_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-applied_at']
        verbose_name = 'Member referral reward'
        verbose_name_plural = 'Member referral rewards'

    def __str__(self):
        return (
            f'Referral: {self.referred_member.reg_no} ← {self.referrer.reg_no} '
            f'({self.status})'
        )


class AttendanceIngestEvent(models.Model):
    """
    Append-only ledger for punches arriving from Fly ADMS / webhook.

    Device-facing /iclock stays on the Fly relay; this table records every
    accepted desk-side ingest with hash + optional Fly source id for dedupe.
    """

    EVENT_PUNCH = 'punch'
    EVENT_KIND_CHOICES = [
        (EVENT_PUNCH, 'Punch'),
    ]

    MATCH_MAPPED = 'mapped'
    MATCH_UNMAPPED = 'unmapped'
    MATCH_CHOICES = [
        (MATCH_MAPPED, 'Mapped'),
        (MATCH_UNMAPPED, 'Unmapped'),
    ]

    device = models.ForeignKey(
        Device,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='ingest_events',
    )
    device_sn = models.CharField(max_length=64, blank=True, default='', db_index=True)
    device_user_id = models.CharField(max_length=32, db_index=True)
    occurred_at_device = models.DateTimeField(db_index=True)
    received_at_server = models.DateTimeField(auto_now_add=True, db_index=True)
    event_kind = models.CharField(max_length=16, choices=EVENT_KIND_CHOICES, default=EVENT_PUNCH)
    verify_type = models.PositiveSmallIntegerField(default=0)
    status = models.PositiveSmallIntegerField(default=0)
    raw_event_hash = models.CharField(max_length=64, unique=True)
    source_event_id = models.CharField(
        max_length=64,
        blank=True,
        default='',
        help_text='Fly punch queue id (or other upstream idempotency key)',
    )
    raw_line = models.CharField(max_length=255, blank=True, default='')
    match_state = models.CharField(
        max_length=16,
        choices=MATCH_CHOICES,
        default=MATCH_UNMAPPED,
    )
    member = models.ForeignKey(
        Member,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='attendance_ingest_events',
    )

    class Meta:
        ordering = ['-occurred_at_device', '-id']
        verbose_name = 'Attendance ingest event'
        verbose_name_plural = 'Attendance ingest events'
        constraints = [
            models.UniqueConstraint(
                fields=['source_event_id'],
                condition=~models.Q(source_event_id=''),
                name='uniq_ingest_source_event_id',
            ),
        ]
        indexes = [
            models.Index(fields=['device_user_id', 'occurred_at_device']),
            models.Index(fields=['match_state', 'received_at_server']),
        ]

    def __str__(self):
        return f'{self.device_user_id} @ {self.occurred_at_device} ({self.match_state})'


class AttendanceRecord(models.Model):
    """One Present/Absent mark per member per calendar day (no check-in/out times)."""

    STATUS_PRESENT = 'present'
    STATUS_ABSENT = 'absent'
    STATUS_CHOICES = [
        (STATUS_PRESENT, 'Present'),
        (STATUS_ABSENT, 'Absent'),
    ]

    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='attendance_records',
    )
    date = models.DateField(db_index=True, help_text='Attendance day')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES)
    marked_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='attendance_marks',
    )
    marked_at = models.DateTimeField(auto_now=True)
    notes = models.CharField(max_length=255, blank=True, default='')
    ingest_event = models.ForeignKey(
        'AttendanceIngestEvent',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='attendance_records',
        help_text='Last ingest event that set this daily record',
    )

    class Meta:
        ordering = ['-date', 'member__name']
        verbose_name = 'Attendance record'
        verbose_name_plural = 'Attendance records'
        constraints = [
            models.UniqueConstraint(
                fields=['member', 'date'],
                name='uniq_attendance_member_date',
            ),
        ]
        indexes = [
            models.Index(fields=['date', 'status']),
            models.Index(fields=['member', 'date']),
        ]

    def __str__(self):
        return f'{self.member.reg_no} {self.date} {self.status}'


class PunchLog(models.Model):
    """Operational punch projection from eSSL/ZKTeco ATTLOG (via Fly → desk ingest)."""

    device_sn = models.CharField(max_length=64, blank=True, default='', db_index=True)
    pin = models.CharField(max_length=32, db_index=True, help_text='Device user ID / PIN from ATTLOG')
    punched_at = models.DateTimeField(db_index=True)
    status = models.PositiveSmallIntegerField(
        default=0,
        help_text='ATTLOG status: 0=check-in, 1=check-out, …',
    )
    verify_type = models.PositiveSmallIntegerField(
        default=0,
        help_text='ATTLOG verify type: 15=face, 1=fingerprint, …',
    )
    member = models.ForeignKey(
        Member,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='punch_logs',
    )
    raw_line = models.CharField(max_length=255, blank=True, default='')
    source_event_id = models.CharField(
        max_length=64,
        blank=True,
        default='',
        db_index=True,
        help_text='Upstream Fly / webhook event id when provided',
    )
    ingest_event = models.OneToOneField(
        AttendanceIngestEvent,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='punch_log',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-punched_at']
        verbose_name = 'Punch log'
        verbose_name_plural = 'Punch logs'
        constraints = [
            models.UniqueConstraint(
                fields=['device_sn', 'pin', 'punched_at'],
                name='uniq_punch_device_pin_time',
            ),
        ]
        indexes = [
            models.Index(fields=['member', 'punched_at']),
            models.Index(fields=['pin', 'punched_at']),
        ]

    def __str__(self):
        who = self.member.reg_no if self.member_id else 'unmapped'
        return f'{self.pin} @ {self.punched_at} ({who})'
