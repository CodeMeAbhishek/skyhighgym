from django.db import models
from django.utils import timezone # Import timezone for default dates
from datetime import date, timedelta # Import date and timedelta for status calculation
from dateutil.relativedelta import relativedelta # Import relativedelta for accurate month addition


class VisibleMemberManager(models.Manager):
    """Member.objects — excludes owner-hidden members (vault)."""

    def get_queryset(self):
        return super().get_queryset().filter(is_hidden=False)


class VisibleMemberChildManager(models.Manager):
    """<child>.objects — excludes rows that belong to owner-hidden members."""

    def get_queryset(self):
        return super().get_queryset().exclude(member__is_hidden=True)


# Manager order matters: ``all_objects`` is declared first so it is the default
# manager. Reverse relations (member.payments), form uniqueness checks, FK
# traversal and door/punch logic keep seeing hidden members; UI, reports and
# the mobile API go through ``objects`` and never do.


class PaymentHistory(models.Model):
    all_objects = models.Manager()
    objects = VisibleMemberChildManager()

    PAYMENT_TYPE_CHOICES = [
        ('GYM', 'Gym'),
        ('PP', 'Personal Programme'),
        ('FREEZE', 'Freeze charge'),
        ('UPGRADE', 'Membership upgrade'),
        ('RESALE', 'Membership resale'),
        ('TRANSFER', 'Transfer fee'),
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
        ('BANK_TRANSFER', 'Bank Transfer'),
        ('ONLINE', 'Online'),
        ('WALLET', 'Wallet'),
        ('CHEQUE', 'Cheque'),
        ('OTHER', 'Other'),
    ])
    transaction_id = models.CharField(max_length=100, blank=True)
    bank_name = models.CharField(max_length=100, blank=True, default='')
    cheque_number = models.CharField(max_length=50, blank=True, default='')
    approve_code = models.CharField(max_length=50, blank=True, default='')
    card_type = models.CharField(max_length=40, blank=True, default='')
    upi_or_ref = models.CharField(
        max_length=100,
        blank=True,
        default='',
        help_text='Mobile / UPI Id / Aadhaar ref for online payment',
    )
    invoice_date = models.DateField(null=True, blank=True)
    rem_amount_due_date = models.DateField(null=True, blank=True)
    apply_taxes = models.BooleanField(default=True)
    generate_invoice = models.BooleanField(
        default=True,
        help_text='When True, allocate an invoice number on save if empty',
    )
    invoice_number = models.CharField(
        max_length=100,
        blank=True,
        default='',
        db_index=True,
        help_text='Sequential tax invoice / receipt number when issued (never reused)',
    )
    cgst_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, default=None)
    sgst_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, default=None)
    coupon = models.ForeignKey(
        'Coupon',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='payments',
    )
    coupon_code = models.CharField(max_length=64, blank=True, default='', db_index=True)
    discount_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
        help_text='Discount applied from coupon or manual sale adjustment (₹)',
    )
    surcharge_amount = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
        help_text='Manual surcharge added on sale (₹)',
    )
    created_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='recorded_payments',
        help_text='Staff user who created this payment / invoice',
    )

    # Optional link for refunds to reference the original successful payment
    refers_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='refunds')
    # Balance / dues receipt → the open invoice it settles (not a refund)
    clears_payment = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='balance_receipts',
        help_text='When set, this row is a dues collection against that invoice.',
    )

    def __str__(self):
        return f"{self.member.name} - Payment on {self.payment_date} ({self.get_payment_type_display()})"

    class Meta:
        ordering = ['-payment_date']
        verbose_name_plural = "Payment histories"
        indexes = [
            models.Index(fields=['member', 'payment_date'], name='ph_member_date_idx'),
            models.Index(fields=['member', 'payment_type', 'payment_date'], name='ph_member_type_date_idx'),
        ]
        constraints = [
            # Blank invoice_number allowed many times; issued numbers must be unique forever.
            models.UniqueConstraint(
                fields=['invoice_number'],
                condition=~models.Q(invoice_number=''),
                name='ph_unique_invoice_number_nonzero',
            ),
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
            if self.clears_payment_id:
                raise ValidationError('A payment cannot be both a refund and a dues collection.')
            if self.payment_type != self.refers_to.payment_type:
                raise ValidationError('Refund type must match the original payment type.')
            # Ensure refund does not exceed refundable remainder
            already_refunded = (self.refers_to.refunds
                .aggregate(total=models.Sum('amount'))['total'] or 0)
            if self.amount <= 0 or self.amount > (self.refers_to.amount - already_refunded):
                raise ValidationError('Refund amount exceeds remaining refundable amount.')

        # Dues collection must point at a non-refund open invoice for the same member
        if self.clears_payment_id:
            original = self.clears_payment
            if original is None:
                raise ValidationError('Linked invoice for dues collection was not found.')
            if original.refers_to_id or original.clears_payment_id:
                raise ValidationError('Dues collection must link to the original sale invoice.')
            if original.member_id != self.member_id:
                raise ValidationError('Dues collection must belong to the same member as the invoice.')
            if self.payment_type and original.payment_type and self.payment_type != original.payment_type:
                raise ValidationError('Dues collection type must match the original invoice.')

        # Payment method validation (allow blank for unknown)
        valid_methods = {
            'CASH', 'CARD', 'UPI', 'BANK_TRANSFER',
            'ONLINE', 'WALLET', 'CHEQUE', 'OTHER', '',
        }
        if self.payment_method not in valid_methods:
            raise ValidationError('Invalid payment method.')

        # Reconciliation validation: payment type must align with linked period (if set)
        # Fee-style types (freeze / transfer) are not GYM/PP programme payments.
        if self.period and self.payment_type not in ('FREEZE', 'TRANSFER', 'UPGRADE', 'RESALE'):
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
                    'clears_payment_id': old.clears_payment_id,
                    'invoice_number': old.invoice_number or '',
                    'apply_taxes': bool(old.apply_taxes),
                    'cgst_amount': str(old.cgst_amount) if old.cgst_amount is not None else None,
                    'sgst_amount': str(old.sgst_amount) if old.sgst_amount is not None else None,
                }

        # Auto-attach to a matching period by type & date if period is not explicitly set
        if (
            not self.period
            and self.member_id
            and self.payment_date
            and self.payment_type in ('GYM', 'PP')
        ):
            mtype = 'Gym' if self.payment_type == 'GYM' else 'Personal Programme'
            match = (MemberMembership.all_objects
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
                'clears_payment_id': self.clears_payment_id,
                'invoice_number': self.invoice_number or '',
                'apply_taxes': bool(self.apply_taxes),
                'cgst_amount': str(self.cgst_amount) if self.cgst_amount is not None else None,
                'sgst_amount': str(self.sgst_amount) if self.sgst_amount is not None else None,
            }
            PaymentAuditLog.objects.create(
                payment=self,
                payment_ref=str(self.pk),
                change_type='update' if is_update else 'create',
                before=before,
                after=after,
            )
        except Exception:
            # Don't let audit logging failures prevent payment saving
            pass


class PaymentInvoiceLine(models.Model):
    """
    One plan row on a tax invoice. Multi-plan sales share one PaymentHistory
    (one Bill No) with N lines; single-plan sales use one line.
    """
    payment = models.ForeignKey(
        PaymentHistory,
        on_delete=models.CASCADE,
        related_name='invoice_lines',
    )
    period = models.ForeignKey(
        'MemberMembership',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='invoice_lines',
    )
    package = models.ForeignKey(
        'MembershipPackage',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='invoice_lines',
    )
    line_no = models.PositiveSmallIntegerField(default=1)
    plan_name = models.CharField(max_length=120, blank=True, default='')
    program_type = models.CharField(max_length=2, blank=True, default='')
    program_label = models.CharField(max_length=64, blank=True, default='')
    duration_label = models.CharField(max_length=64, blank=True, default='')
    sessions = models.PositiveIntegerField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    class Meta:
        ordering = ['line_no', 'pk']
        verbose_name = 'Payment invoice line'
        verbose_name_plural = 'Payment invoice lines'

    def __str__(self):
        return f'Line {self.line_no}: {self.plan_name or self.program_label} (₹{self.amount})'


class PaymentModeSplit(models.Model):
    """
    One payment-mode row on a split payment.
    Single-mode payments have no rows here; mode_splits is empty.
    With rows: PaymentHistory.payment_method = mode of the largest part (backward compat).
    """
    PAYMENT_METHOD_CHOICES = [
        ('CASH', 'Cash'),
        ('CARD', 'Card'),
        ('UPI', 'UPI'),
        ('BANK_TRANSFER', 'Bank Transfer'),
        ('ONLINE', 'Online'),
        ('WALLET', 'Wallet'),
        ('CHEQUE', 'Cheque'),
        ('OTHER', 'Other'),
    ]

    payment = models.ForeignKey(
        PaymentHistory,
        on_delete=models.CASCADE,
        related_name='mode_splits',
    )
    line_no = models.PositiveSmallIntegerField(default=1)
    payment_method = models.CharField(max_length=50, choices=PAYMENT_METHOD_CHOICES)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    transaction_id = models.CharField(max_length=100, blank=True, default='')
    upi_or_ref = models.CharField(max_length=100, blank=True, default='')

    class Meta:
        ordering = ['line_no', 'pk']
        verbose_name = 'Payment mode split'
        verbose_name_plural = 'Payment mode splits'

    def __str__(self):
        return f'Split {self.line_no}: {self.payment_method} ₹{self.amount}'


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
    is_device_blocked = models.BooleanField(
        default=False,
        help_text='Software flag for Essl/device deny (Block from Essl). Separate from membership freeze.',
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
    first_name = models.CharField(max_length=50, blank=True, default='')
    last_name = models.CharField(max_length=50, blank=True, default='')
    client_id = models.CharField(
        max_length=40,
        blank=True,
        default='',
        help_text='Unique door User ID on the reader (GymOWl Client Id). ATTLOG PIN matches this — not Reg No.',
    )
    address = models.TextField(blank=True, default='', verbose_name='Residential address')
    emergency_contact_name = models.CharField(max_length=100, blank=True, default='')
    emergency_contact_number = models.CharField(max_length=20, blank=True, default='')
    MARITAL_SINGLE = 'single'
    MARITAL_MARRIED = 'married'
    MARITAL_CHOICES = [
        (MARITAL_SINGLE, 'Single'),
        (MARITAL_MARRIED, 'Married'),
    ]
    marital_status = models.CharField(
        max_length=16,
        choices=MARITAL_CHOICES,
        blank=True,
        default='',
    )
    anniversary_date = models.DateField(null=True, blank=True)
    is_vaccinated = models.BooleanField(null=True, blank=True)
    vaccination_document = models.FileField(
        upload_to='members/vaccination/',
        null=True,
        blank=True,
    )
    has_aadhaar_card = models.BooleanField(null=True, blank=True)
    aadhaar_document = models.FileField(
        upload_to='members/aadhaar/',
        null=True,
        blank=True,
    )
    gstin = models.CharField(max_length=20, blank=True, default='', verbose_name='GSTIN')
    firm_name = models.CharField(max_length=120, blank=True, default='')
    firm_employee_name = models.CharField(max_length=120, blank=True, default='')
    firm_address = models.TextField(blank=True, default='')
    BLOOD_GROUP_CHOICES = [
        ('A+', 'A+'), ('A-', 'A-'),
        ('B+', 'B+'), ('B-', 'B-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'),
        ('O+', 'O+'), ('O-', 'O-'),
        ('Unknown', 'Unknown'),
    ]
    blood_group = models.CharField(
        max_length=8,
        blank=True,
        default='',
        choices=BLOOD_GROUP_CHOICES,
        verbose_name='Blood group',
        help_text='Shown on member ID card when set',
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
    photo_version = models.PositiveIntegerField(
        default=0,
        help_text='Bumps on each photo upload/clear so clients can bust image caches.',
    )
    is_hidden = models.BooleanField(
        default=False,
        db_index=True,
        help_text='Owner vault: hidden from all lists, reports, exports and the mobile app.',
    )
    hidden_at = models.DateTimeField(null=True, blank=True)
    hidden_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )

    all_objects = models.Manager()
    objects = VisibleMemberManager()

    def sync_name_from_parts(self):
        """Keep canonical name in sync with first/last when those are set."""
        parts = f'{(self.first_name or "").strip()} {(self.last_name or "").strip()}'.strip()
        if parts:
            self.name = parts
        elif self.name and not (self.first_name or self.last_name):
            bits = (self.name or '').strip().split(None, 1)
            self.first_name = bits[0] if bits else ''
            self.last_name = bits[1] if len(bits) > 1 else ''

    def save(self, *args, **kwargs):
        self.sync_name_from_parts()
        super().save(*args, **kwargs)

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
        return bool((self.photo_cloudinary_id or '').strip() or self.photo)

    @property
    def terminal_pin(self):
        """Reader User ID / ATTLOG PIN: Member.client_id (SSOT), else 10-digit phone."""
        cid = (self.client_id or '').strip()
        if cid:
            return cid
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

    ROLE_PRIMARY = 'P'
    ROLE_SECONDARY = 'S'
    ROLE_TERTIARY = 'T'
    ROLE_QUATERNARY = 'Q'
    ROLE_CHOICES = (
        (ROLE_PRIMARY, 'Primary (P)'),
        (ROLE_SECONDARY, 'Secondary (S)'),
        (ROLE_TERTIARY, 'Tertiary (T)'),
        (ROLE_QUATERNARY, 'Quaternary (Q)'),
    )

    serial_number = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=100, blank=True, default='')
    model = models.CharField(max_length=100, blank=True, default='')
    # GymOWl header uses device_type P/S; blank = fall back to list order in header.
    device_type = models.CharField(
        max_length=1,
        choices=ROLE_CHOICES,
        blank=True,
        default='',
        help_text='Header label (P/S/…). Secondary door readers should be S.',
    )
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Command queued to send on the device's next getrequest poll (cleared after sent).
    # Examples: "C:DATA:USERINFO", "C:DATA:ATTLOG"
    pending_command = models.CharField(max_length=500, blank=True, default='')

    class Meta:
        ordering = ['name', 'serial_number']
        verbose_name = 'Device'
        verbose_name_plural = 'Devices'

    def __str__(self):
        label = (self.name or '').strip() or self.serial_number
        return f'{label} ({self.serial_number})'

    def header_role(self, fallback: str = 'P') -> str:
        role = (self.device_type or '').strip().upper()
        if role in {c[0] for c in self.ROLE_CHOICES}:
            return role
        return fallback


class DevicePinUser(models.Model):
    """
    Name record synced from the biometric device's user table (USERINFO).

    When the device pushes USERINFO, we store PIN → Name here so staff can
    identify unmapped punches without needing physical access to the device.
    Auto-match attempts are made when a new USERINFO record arrives.
    """

    device = models.ForeignKey(
        Device,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pin_users',
    )
    device_sn = models.CharField(max_length=64, blank=True, default='', db_index=True)
    pin = models.CharField(max_length=50, db_index=True)
    name = models.CharField(max_length=100, blank=True, default='')
    card_no = models.CharField(max_length=64, blank=True, default='')
    privilege = models.IntegerField(default=0)
    # Remaining fields the reader reported (Grp, TZ, Verify, Expires, StartDatetime, EndDatetime, ...),
    # keys lower-cased. Passwd and Card are never stored here.
    device_fields = models.JSONField(default=dict, blank=True)
    synced_at = models.DateTimeField(auto_now=True)
    # If a member was auto-matched from the name
    matched_member = models.ForeignKey(
        'Member',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='device_pin_users',
    )

    class Meta:
        unique_together = [('device_sn', 'pin')]
        ordering = ['pin']
        verbose_name = 'Device PIN User'
        verbose_name_plural = 'Device PIN Users'

    def __str__(self):
        return f'{self.pin} → {self.name or "(no name)"}'


class DeviceBioTemplate(models.Model):
    """
    Face/fingerprint template a device uploaded (POST cdata.aspx?table=BIODATA).

    The device uploads by itself right after an enrollment. raw_line keeps the device's
    own field string ('Pin=..<TAB>No=..<TAB>Index=..<TAB>Type=..<TAB>..<TAB>Tmp=..') so it
    can be relayed verbatim to the other readers as 'DATA UPDATE BIODATA <raw_line>'.

    Type codes: 1=fingerprint, 9=visible-light face (ZKTeco PUSH protocol).
    """
    BIO_FACE = 9
    BIO_FINGER = 1

    device = models.ForeignKey(
        Device,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='bio_templates',
    )
    pin = models.CharField(max_length=50, db_index=True)
    bio_type = models.IntegerField(default=BIO_FACE)
    bio_no = models.IntegerField(default=0)
    bio_index = models.IntegerField(default=0)
    raw_line = models.TextField(default='')
    template_hash = models.CharField(max_length=40, default='')
    received_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('device', 'pin', 'bio_type', 'bio_no', 'bio_index')]
        ordering = ['pin', 'bio_type']
        verbose_name = 'Device Bio Template'
        verbose_name_plural = 'Device Bio Templates'

    def __str__(self):
        bio_label = 'Face' if self.bio_type == self.BIO_FACE else 'Finger'
        return f'{self.pin} {bio_label} @ {self.device}'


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
    CATEGORY_TRANSFORMATION = 'TRANSFORMATION'
    CATEGORY_CHOICES = [
        (CATEGORY_GENERAL, 'General Training'),
        (CATEGORY_PT, 'Personal Training'),
        (CATEGORY_COMPLETE, 'Complete Fitness'),
        (CATEGORY_GROUP, 'Group Exercise'),
        (CATEGORY_TRANSFORMATION, 'Transformation'),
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
        help_text='List / MRP price shown on the catalogue and used as the default sale amount',
    )
    base_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Minimum authorized sell price (hard floor after discount)',
    )
    tax_rate_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=6.00,
        verbose_name='GST rate (%)',
        help_text=(
            'Usually 18. When Apply taxes is checked on a sale, this rate is used '
            'and shown on the invoice as CGST + SGST (half each).'
        ),
    )
    program_type = models.CharField(
        max_length=2,
        choices=[('GP', 'General Programme'), ('PP', 'Personal Programme')],
        default='GP',
        help_text='Which programme this package belongs to by default',
    )
    upgrade_grace_days = models.PositiveIntegerField(
        default=0,
        verbose_name='Extra days after upgrade',
        help_text=(
            'Default extra access days added to the membership end date when a member '
            'upgrades into this package. Staff can override on the upgrade form.'
        ),
    )
    is_active = models.BooleanField(default=True)
    sort_order = models.PositiveIntegerField(
        default=1,
        verbose_name='Display order',
        help_text='Position in package lists (1 = first, 2 = second, …).',
    )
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
        """Return inclusive end_date: last usable day is one before the next anniversary."""
        from members.utils.membership_dates import end_date_for_duration

        return end_date_for_duration(
            start_date,
            self.duration_value,
            self.duration_unit,
            add_on_days=add_on_days,
        )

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

    all_objects = models.Manager()
    objects = VisibleMemberChildManager()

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
    trainer = models.ForeignKey(
        'Employee',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='trained_memberships',
        help_text='Optional trainer assigned to this membership period',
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
    freeze_count = models.PositiveIntegerField(
        default=0,
        help_text='How many times this membership period has been frozen (for freeze_frequency policy)',
    )
    freeze_pending = models.BooleanField(
        default=False,
        help_text='Scheduled freeze not yet active (start date is in the future).',
    )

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
        """Ensure the provided date range is valid: start_date <= end_date.

        Same-day start and end is allowed (1-day plans).

        Args:
            start_date: date object
            end_date: date object

        Returns:
            tuple[bool, str | None]: (is_valid, error_message)
        """
        if not start_date or not end_date:
            return False, "Both start date and end date are required."
        if end_date < start_date:
            from members.utils.client_messages import format_display_date
            return False, (
                f"End date ({format_display_date(end_date)}) must be on or after "
                f"start date ({format_display_date(start_date)})."
            )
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
        # Already-transferred shells keep their dates but no longer occupy the slot —
        # excluding them lets a period be transferred back / re-homed on the same dates.
        qs = member.memberships.filter(
            membership_type=membership_type,
            program_type=program_type,
            start_date__lte=end_date,
            end_date__gte=start_date,
            transferred_to__isnull=True,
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
            from members.utils.client_messages import format_display_date

            type_label = f"{membership_type} ({program_type})"
            new_range = (
                f"{format_display_date(start_date)} to {format_display_date(end_date)}"
            )
            existing_range = (
                f"{format_display_date(conflict.start_date)} to "
                f"{format_display_date(conflict.end_date)}"
            )
            return False, (
                f"This {type_label} membership ({new_range}) overlaps an existing "
                f"{type_label} membership ({existing_range}). "
                f"Choose a different date range, or extend the existing membership instead."
            )

        return True, None

    def get_status(self):
        """Get the current status of this membership."""
        from django.utils import timezone
        today = timezone.now().date()
        
        # Check transfer status first - if transferred, mark as Expired - Transferred
        if self.transferred_to is not None:
            return "Expired - Transferred"

        if self.is_suspended:
            return "Frozen"
        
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

    def suspend(self, reason, suspension_end_date=None, suspended_by=None, suspension_start_date=None):
        """Freeze now or schedule a future freeze. End date extends only on unfreeze."""
        from django.utils import timezone

        today = timezone.localdate()
        start = suspension_start_date or today
        self.suspension_start_date = start
        self.suspension_end_date = suspension_end_date
        self.suspension_reason = reason or ''
        self.suspended_by = suspended_by
        if start <= today:
            self.is_suspended = True
            self.freeze_pending = False
            self.suspended_at = timezone.now()
            self.freeze_count = int(self.freeze_count or 0) + 1
        else:
            self.is_suspended = False
            self.freeze_pending = True
            self.suspended_at = None
        self.save()
        self.refresh_status(save=True)

    def activate_pending_freeze(self):
        """Turn a scheduled freeze into an active freeze (used by nightly job)."""
        from django.utils import timezone

        if not self.freeze_pending or self.is_suspended:
            return False
        self.is_suspended = True
        self.freeze_pending = False
        self.suspended_at = timezone.now()
        if not self.suspension_start_date:
            self.suspension_start_date = timezone.localdate()
        self.freeze_count = int(self.freeze_count or 0) + 1
        self.save()
        self.refresh_status(save=True)
        return True

    def unsuspend(self, unsuspended_by=None):
        """Unfreeze membership and extend end_date by calendar days actually frozen."""
        from datetime import timedelta

        from django.utils import timezone
        
        today = timezone.localdate()
        was_active = bool(self.is_suspended)
        start = self.suspension_start_date or (self.suspended_at.date() if self.suspended_at else today)
        frozen_days = max(0, (today - start).days) if was_active else 0
        if frozen_days and self.end_date:
            self.end_date = self.end_date + timedelta(days=frozen_days)

        self.is_suspended = False
        self.freeze_pending = False
        self.suspension_start_date = None
        self.suspension_end_date = None
        self.suspension_reason = ""
        self.suspended_by = None
        self.suspended_at = None
        self.save()
        self.refresh_status(save=True)
        return frozen_days
    
    def save(self, *args, **kwargs):
        """Override save to add audit tracking"""
        from .audit_utils import log_audit
        
        # Capture data before save for updates
        before_data = None
        is_update = self.pk is not None
        
        if is_update:
            try:
                old_instance = MemberMembership.all_objects.get(pk=self.pk)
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


class MembershipSettings(models.Model):
    """Singleton membership lifecycle policy (GymOWl Configuration freeze parity)."""

    allow_freeze_membership = models.BooleanField(
        default=True,
        help_text='When off, staff cannot freeze memberships from the UI.',
    )
    minimum_freeze_days = models.PositiveIntegerField(
        default=1,
        help_text='Minimum freeze length in calendar days (planned end date).',
    )
    maximum_freeze_days = models.PositiveIntegerField(
        default=90,
        help_text='Maximum freeze length in calendar days (0 = no upper limit).',
    )
    freeze_frequency = models.PositiveIntegerField(
        null=True,
        blank=True,
        help_text='Max freezes allowed per membership period (blank = unlimited).',
    )
    default_freeze_fee = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=0,
        help_text='Default freeze charge amount (0 = no fee unless staff enters one).',
    )
    require_freeze_fee = models.BooleanField(
        default=False,
        help_text='When on, staff must collect a freeze fee (amount > 0) to freeze.',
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
        return 'Membership Settings'


# Seeded from GymOWl Configuration → Term & Conditions (All) — Skyhigh live 2026-11-27.
DEFAULT_INVOICE_TERMS = (
    'RULES AND CONDITIONS\n'
    '1. Right of admission/renewal/termination are reserved to authority by the gym.\n'
    '2. The gymnasium is open to members of all communities, irrespective of their caste or creed.\n'
    '3. All fees will be received strictly in advance Fees once paid will not be refunded or '
    'transferred to other person under any circumstances.\n'
    '4. Name of those members who are in arrears of fees from maximum of one month will be '
    'struck off from the Register / admission. If needed then legal action will be indicated by '
    'Our Firm and re-admission will be granted only after payment of all arrears.\n'
    '5. Our Firm holds the rights to discontinue or restrict facilities without prior notice.\n'
    '6. Members will use Equipment/Facilities with due care and cautions and keep the same in the '
    'proper place after use.\n'
    '7. Any loss or damage to the Equipment/Facilities resulting due to careless handing will have '
    'to be made good in condition by members concerned person by own.\n'
    '8. Any member desiring to discontinue his/her membership will properly need to inform the '
    'Manager in one month advance.\n'
    '9. Valuables / electronic items given by the members to keep in the office for safe custody '
    "will be accepted strictly at concerned member's risk. Managements is not responsible for any "
    'loss or damage of the same.\n'
    '10. Member shall avail of the facilities at their can risk and liability, the Our Firm will '
    'not be liable for any accidents/mishaps or injuries to the member during the course of their '
    'presence in the gymnasium.\n'
    '11. Medical check ups are compulsory when inform by Gym management.\n'
    '12. Members enrolling with a history of previous illness / ailments/operation / prior diet '
    'programs/post pregnancy will do so at their own risk.\n'
    '13. Members are requested to give proper information regarding history of previous illness/ '
    'ailments/operations/pregnancy at the time of enrolling, Our Firm shall not be liable for any '
    'injury / health illness / impact to the improper health condition.\n'
    '14. No Cardio Machine will be allowed to use more than 15 Minutes.\n'
    '15. The gymnasium/Our Firm will not be working due to the pandemic situation (will follow the '
    'Govt. guidelines) the paid fees will not be able to refund/transfer in such conditions or not '
    'able to extend the membership period.\n'
    '16.  Member is allowed to avail the Gym facility once in a day only.\n'
    'Note : Consult your Physician before starting the program.'
)


class GymTaxSettings(models.Model):
    """Singleton gym GST / SAC / POS / invoice T&Cs / template size.

    UI (Setting → Tax & Invoice) owns runtime values. ``.env`` GYM_GSTIN /
    GYM_SAC_CODE / GYM_PLACE_OF_SUPPLY seed tax fields on first create.
    """

    TEMPLATE_A4 = 'A4'
    TEMPLATE_A5 = 'A5'
    TEMPLATE_DOUBLE_A5 = 'DOUBLE_A5'
    TEMPLATE_SIZE_CHOICES = [
        (TEMPLATE_A4, 'A4'),
        (TEMPLATE_A5, 'A5'),
        (TEMPLATE_DOUBLE_A5, 'Double A5'),
    ]

    gstin = models.CharField(
        max_length=20,
        blank=True,
        default='',
        verbose_name='GSTIN',
        help_text='Gym GSTIN shown on tax invoices. Blank hides GST NO on the bill.',
    )
    sac_code = models.CharField(
        max_length=16,
        blank=True,
        default='999723',
        verbose_name='SAC code',
        help_text='Service Accounting Code for fitness centre services (GymOWl uses 999723).',
    )
    place_of_supply = models.CharField(
        max_length=64,
        blank=True,
        default='Gujarat',
        verbose_name='Place of supply',
        help_text='Place of supply printed on tax invoices.',
    )
    terms_all = models.TextField(
        blank=True,
        default='',
        verbose_name='Term & Conditions (All)',
        help_text='Printed on invoices when no GP/PP-specific terms apply.',
    )
    terms_gp = models.TextField(
        blank=True,
        default='',
        verbose_name='Term & Conditions (General Training)',
        help_text='Optional override for General Programme invoices.',
    )
    terms_pp = models.TextField(
        blank=True,
        default='',
        verbose_name='Term & Conditions (Personal Training)',
        help_text='Optional override for Personal Programme invoices.',
    )
    template_size = models.CharField(
        max_length=16,
        choices=TEMPLATE_SIZE_CHOICES,
        default=TEMPLATE_A4,
        verbose_name='Template Size',
        help_text='Invoice page size (GymOWl Configuration parity).',
    )
    invoice_prefix = models.CharField(
        max_length=16,
        blank=True,
        default='SHGF',
        verbose_name='Invoice prefix',
        help_text='Bill series prefix for new invoices (GymOWl-style PREFIX/FY/N). Default SHGF.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        from members.utils.invoice_series import normalize_invoice_prefix

        self.pk = 1
        self.gstin = (self.gstin or '').strip().upper()
        self.sac_code = (self.sac_code or '').strip() or '999723'
        self.place_of_supply = (self.place_of_supply or '').strip() or 'Gujarat'
        self.invoice_prefix = normalize_invoice_prefix(self.invoice_prefix)
        if not (self.terms_all or '').strip():
            self.terms_all = DEFAULT_INVOICE_TERMS
        size = (self.template_size or self.TEMPLATE_A4).strip().upper()
        if size not in {c[0] for c in self.TEMPLATE_SIZE_CHOICES}:
            size = self.TEMPLATE_A4
        self.template_size = size
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    def terms_for_program(self, program_type: str = '') -> str:
        """Resolve T&Cs text like GymOWl All / General / Personal radios."""
        pt = (program_type or '').strip().upper()
        if pt == 'PP' and (self.terms_pp or '').strip():
            return self.terms_pp.strip()
        if pt == 'GP' and (self.terms_gp or '').strip():
            return self.terms_gp.strip()
        return (self.terms_all or DEFAULT_INVOICE_TERMS).strip()

    @classmethod
    def load(cls):
        from django.conf import settings as django_settings

        defaults = {
            'gstin': (getattr(django_settings, 'GYM_GSTIN', '') or '').strip().upper(),
            'sac_code': (
                getattr(django_settings, 'GYM_SAC_CODE', '999723') or '999723'
            ).strip()
            or '999723',
            'place_of_supply': (
                getattr(django_settings, 'GYM_PLACE_OF_SUPPLY', 'Gujarat') or 'Gujarat'
            ).strip()
            or 'Gujarat',
            'terms_all': DEFAULT_INVOICE_TERMS,
            'template_size': cls.TEMPLATE_A4,
            'invoice_prefix': 'SHGF',
        }
        obj, created = cls.objects.get_or_create(pk=1, defaults=defaults)
        if not created and not (obj.terms_all or '').strip():
            obj.terms_all = DEFAULT_INVOICE_TERMS
            obj.save(update_fields=['terms_all', 'updated_at'])
        return obj

    def __str__(self):
        return 'Tax & Invoice Settings'


class GymProfileSettings(models.Model):
    """Singleton facility profile (GymOWl Setting → Gym Details parity).

    UI (Setting → Gym Details) owns runtime brand/contact/address/logo.
    ``.env`` ``GYM_*`` values seed on first create. GSTIN stays on
    ``GymTaxSettings`` (Tax & Invoice) — shown read-only with a link.
    """

    name = models.CharField(max_length=120, blank=True, default='')
    short_name = models.CharField(max_length=32, blank=True, default='')
    branch = models.CharField(max_length=64, blank=True, default='')
    address = models.TextField(blank=True, default='')
    contact = models.CharField(max_length=120, blank=True, default='')
    tagline = models.CharField(max_length=120, blank=True, default='')
    accent_color = models.CharField(max_length=16, blank=True, default='')
    logo = models.ImageField(
        upload_to='gym/logo/',
        blank=True,
        null=True,
        help_text='Legacy local logo (desk/EXE). Prefer logo_cloudinary_id on web.',
    )
    logo_cloudinary_id = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text='Cloudinary public_id for gym logo (survives Render deploys).',
    )
    # Email notification toggles (sent from noreply@skyhighgym.fitness via Resend)
    notify_new_member = models.BooleanField(
        default=True,
        help_text='Send email notification when a new member is registered.',
    )
    notify_membership_expiry = models.BooleanField(
        default=True,
        help_text='Send reminder email when a membership is about to expire.',
    )
    notify_payment_received = models.BooleanField(
        default=False,
        help_text='Send confirmation email to member when payment is recorded.',
    )
    # ── Global notification masters (Configuration → Notifications) ─────────────
    allow_sms = models.BooleanField(
        default=False,
        help_text='Master: auto SMS to members for payment / thank-you / new join. Birthday and due SMS always send. Off by default.',
    )
    allow_email = models.BooleanField(
        default=False,
        help_text='Master: auto email to members for welcome / payment. Birthday and due emails always send. Off by default.',
    )
    allow_owner_sms = models.BooleanField(
        default=False,
        help_text='Unused — owner alerts are email-only. Kept for older rows.',
    )
    allow_owner_email = models.BooleanField(
        default=False,
        help_text='Master: email gym owners on new member / payment / expiry digest. Off by default.',
    )
    allow_owner_login_email = models.BooleanField(
        default=False,
        help_text='Show login and logout alerts in the owner mobile notification bell. Off by default.',
    )
    # ── Terms & attendance ──────────────────────────────────────────────────────
    terms_and_conditions = models.TextField(
        blank=True, default='',
        help_text='T&C text printed on invoices / member cards.',
    )
    attendance_followup_days = models.PositiveSmallIntegerField(
        default=7,
        help_text='Days of inactivity before an attendance follow-up reminder is flagged.',
    )
    # ── Dashboard feature flags ─────────────────────────────────────────────────
    allow_back_date_invoice = models.BooleanField(
        default=False,
        help_text='Allow staff to back-date invoices.',
    )
    # ── Member feature flags ────────────────────────────────────────────────────
    allow_edit_member_profile = models.BooleanField(default=True)
    allow_delete_membership = models.BooleanField(default=False)
    allow_transfer_membership = models.BooleanField(default=False)
    allow_upgrade_membership = models.BooleanField(default=True)
    allow_freeze_membership = models.BooleanField(default=True)
    # ── Sales flags ─────────────────────────────────────────────────────────────
    apply_gst = models.BooleanField(default=False, help_text='Apply GST on invoices.')
    # ── Membership flags ────────────────────────────────────────────────────────
    allow_change_package_start_date = models.BooleanField(default=False)
    allow_addon_days = models.BooleanField(default=False)
    allow_happy_hours = models.BooleanField(default=False)
    # ── Enquiry flags ───────────────────────────────────────────────────────────
    allow_delete_enquiry = models.BooleanField(default=False)
    # ── Attendance flags ────────────────────────────────────────────────────────
    allow_member_search_in_attendance = models.BooleanField(default=True)
    # ── Biometric flags ─────────────────────────────────────────────────────────
    allow_push_fingerprint = models.BooleanField(default=False)
    # Biometric automation — all require allow_push_fingerprint=True to have effect
    auto_enroll_new_members = models.BooleanField(
        default=True,
        help_text='Push new member to biometric device automatically when added.',
    )
    auto_enroll_on_renewal = models.BooleanField(
        default=True,
        help_text='Restore door access and saved face when a suspended member renews.',
    )
    auto_block_on_expiry = models.BooleanField(
        default=True,
        help_text='Automatically block device access when membership expires (runs daily).',
    )
    device_block_grace_days = models.PositiveSmallIntegerField(
        default=0,
        help_text='Days after membership expiry before biometric access is blocked.',
    )
    auto_block_on_freeze = models.BooleanField(
        default=False,
        help_text='Pre-check "also block device" on the freeze form by default.',
    )
    auto_unblock_on_unfreeze = models.BooleanField(
        default=True,
        help_text='Automatically restore device access when a freeze ends.',
    )
    auto_enroll_on_transfer = models.BooleanField(
        default=True,
        help_text='Enroll destination member and remove source member from device on transfer.',
    )
    auto_remove_on_member_delete = models.BooleanField(
        default=True,
        help_text='Remove member PIN from device when the member is deleted from software.',
    )
    # ── Referral ────────────────────────────────────────────────────────────────
    allow_referral = models.BooleanField(default=False, help_text='Allow refer-by-member flow.')
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        self.pk = 1
        self.name = (self.name or '').strip()
        self.short_name = (self.short_name or '').strip()
        self.branch = (self.branch or '').strip()
        self.address = (self.address or '').strip()
        self.contact = (self.contact or '').strip()
        self.tagline = (self.tagline or '').strip()
        self.accent_color = (self.accent_color or '').strip()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass

    @classmethod
    def load(cls):
        from django.conf import settings as django_settings

        defaults = {
            'name': (getattr(django_settings, 'GYM_NAME', '') or '').strip(),
            'short_name': (getattr(django_settings, 'GYM_SHORT_NAME', '') or '').strip(),
            'branch': (getattr(django_settings, 'GYM_BRANCH', '') or '').strip(),
            'address': (getattr(django_settings, 'GYM_ADDRESS', '') or '').strip(),
            'contact': (getattr(django_settings, 'GYM_CONTACT', '') or '').strip(),
            'tagline': (getattr(django_settings, 'GYM_TAGLINE', '') or '').strip(),
            'accent_color': (getattr(django_settings, 'GYM_ACCENT_COLOR', '') or '').strip(),
        }
        obj, _ = cls.objects.get_or_create(pk=1, defaults=defaults)
        return obj

    def __str__(self):
        return 'Gym Details'


class MembershipFreezeEvent(models.Model):
    """Audit/history row for each freeze (GymOWl Freeze Membership table parity)."""

    STATUS_SCHEDULED = 'SCHEDULED'
    STATUS_ACTIVE = 'ACTIVE'
    STATUS_ENDED = 'ENDED'
    STATUS_CANCELLED = 'CANCELLED'
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, 'Scheduled'),
        (STATUS_ACTIVE, 'Active'),
        (STATUS_ENDED, 'Ended'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    membership = models.ForeignKey(
        MemberMembership,
        on_delete=models.CASCADE,
        related_name='freeze_events',
    )
    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='freeze_events',
    )
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    reason = models.TextField(blank=True, default='')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    fee_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    payment = models.ForeignKey(
        PaymentHistory,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='freeze_events',
    )
    also_blocked_device = models.BooleanField(default=False)
    days_applied = models.PositiveIntegerField(
        default=0,
        help_text='Calendar days added to membership end_date when this freeze ended.',
    )
    created_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_freeze_events',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'Freeze {self.member_id}/{self.membership_id} {self.start_date} ({self.status})'


class DeviceCommandLog(models.Model):
    """Queued/dry-run Essl device commands (never auto-fires live hardware)."""

    ACTION_BLOCK = 'BLOCK'
    ACTION_UNBLOCK = 'UNBLOCK'
    ACTION_ENROLL = 'ENROLL'
    ACTION_DELETE = 'DELETE'
    ACTION_CHOICES = [
        (ACTION_BLOCK, 'Block door access'),
        (ACTION_UNBLOCK, 'Allow door access'),
        (ACTION_ENROLL, 'Set up door PIN'),
        (ACTION_DELETE, 'Remove from device'),
    ]
    STATUS_QUEUED = 'QUEUED'
    STATUS_DRY_RUN = 'DRY_RUN'
    STATUS_SENT = 'SENT'
    STATUS_FAILED = 'FAILED'
    STATUS_CHOICES = [
        (STATUS_QUEUED, 'Queued'),
        (STATUS_DRY_RUN, 'Saved in app only'),
        (STATUS_SENT, 'Sent to reader'),
        (STATUS_FAILED, 'Failed'),
    ]

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='device_commands')
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_DRY_RUN)
    device_user_id = models.CharField(max_length=50, blank=True, default='')
    detail = models.TextField(blank=True, default='')
    requested_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='device_commands',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'{self.action} member={self.member_id} ({self.status})'


class DeviceCommandQueue(models.Model):
    """
    Per-device ADMS command queue for live push operations.

    Each row represents one command to deliver to a specific device on its next
    getrequest poll. adms_getrequest dequeues the oldest PENDING row, marks it
    SENT, and returns "C:<cmd_id>:<cmd_body>" to the device. The device then
    POSTs to /iclock/devicecmd.aspx with Return= result, which marks ACK/FAILED.
    """

    STATUS_PENDING = 'PENDING'
    STATUS_SENT = 'SENT'
    STATUS_ACK = 'ACK'      # device explicitly confirmed via devicecmd.aspx
    STATUS_ASSUMED = 'ASSUMED'  # device polled again after delivery — inferred success, not confirmed
    STATUS_FAILED = 'FAILED'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending delivery'),
        (STATUS_SENT, 'Sent to device'),
        (STATUS_ACK, 'Acknowledged by device'),
        (STATUS_ASSUMED, 'Assumed OK (device re-polled, no explicit ACK)'),
        (STATUS_FAILED, 'Failed'),
    ]

    device = models.ForeignKey(
        Device,
        on_delete=models.CASCADE,
        related_name='command_queue',
    )
    cmd_id = models.PositiveIntegerField()
    cmd_body = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    linked_log = models.ForeignKey(
        DeviceCommandLog,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='queue_entries',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    acked_at = models.DateTimeField(null=True, blank=True)
    # Device's Return= value from devicecmd.aspx (0 = OK, -1004 = command not supported by firmware).
    return_code = models.IntegerField(null=True, blank=True)

    class Meta:
        unique_together = [('device', 'cmd_id')]
        ordering = ['created_at', 'pk']

    def __str__(self):
        return f'DeviceCmd {self.device.serial_number} #{self.cmd_id} [{self.status}]'


class PendingSaleDeviceSync(models.Model):
    """
    Transactional outbox for post-sale reader ENROLL/UNBLOCK.

    Written in the same DB transaction as the sale so door sync cannot be lost
    if the process dies after commit. Processed on_commit (happy path) and by
    hourly cron_block_expired (retry). USERPIC is intentionally not on this path.
    """

    STATUS_PENDING = 'pending'
    STATUS_DONE = 'done'
    STATUS_SKIPPED = 'skipped'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_DONE, 'Done'),
        (STATUS_SKIPPED, 'Skipped'),
        (STATUS_FAILED, 'Failed'),
    ]

    ENROLL_NEW = 'new'
    ENROLL_RENEWAL = 'renewal'
    ENROLL_TRANSFER = 'transfer'
    ENROLL_MODE_CHOICES = [
        (ENROLL_NEW, 'New member'),
        (ENROLL_RENEWAL, 'Renewal / upgrade'),
        (ENROLL_TRANSFER, 'Transfer'),
    ]

    member = models.ForeignKey(Member, on_delete=models.CASCADE, related_name='pending_sale_device_syncs')
    membership_id = models.PositiveIntegerField(null=True, blank=True)
    payment_id = models.PositiveIntegerField(null=True, blank=True)
    enroll_mode = models.CharField(max_length=16, choices=ENROLL_MODE_CHOICES, default=ENROLL_RENEWAL)
    detail = models.CharField(max_length=255, blank=True, default='')
    requested_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='pending_sale_device_syncs',
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'pk']
        indexes = [
            models.Index(fields=['status', 'created_at'], name='members_psds_st_cr_idx'),
        ]

    def __str__(self):
        return f'SaleDeviceSync member={self.member_id} [{self.status}] {self.enroll_mode}'


class ScheduledDeviceBlock(models.Model):
    """
    Pre-scheduled BLOCK for membership expiry or unpaid remaining balance.

    Membership expiry: created at sale (end_date + 1 day 05:00 IST).
    Payment due: created when rem_amount > 0 with rem_amount_due_date (due date 05:00 IST).
    Cron/webhook/punch layers pick up PENDING rows where scheduled_at <= now().
    Payment-due rows are cancelled and access restored when rem_amount is cleared.
    """

    STATUS_PENDING = 'PENDING'
    STATUS_DONE = 'DONE'
    STATUS_CANCELLED = 'CANCELLED'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_DONE, 'Executed'),
        (STATUS_CANCELLED, 'Cancelled (membership renewed/transferred)'),
    ]

    KIND_MEMBERSHIP_EXPIRY = 'MEMBERSHIP_EXPIRY'
    KIND_PAYMENT_DUE = 'PAYMENT_DUE'
    KIND_CHOICES = [
        (KIND_MEMBERSHIP_EXPIRY, 'Membership expiry'),
        (KIND_PAYMENT_DUE, 'Payment remaining due'),
    ]

    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='scheduled_blocks',
    )
    membership = models.ForeignKey(
        'MemberMembership',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='scheduled_blocks',
    )
    payment = models.ForeignKey(
        'PaymentHistory',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='scheduled_blocks',
    )
    kind = models.CharField(
        max_length=20,
        choices=KIND_CHOICES,
        default=KIND_MEMBERSHIP_EXPIRY,
        db_index=True,
    )
    scheduled_at = models.DateTimeField()
    executed_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=STATUS_PENDING)
    linked_log = models.ForeignKey(
        DeviceCommandLog,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='scheduled_block',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['scheduled_at']
        indexes = [
            models.Index(fields=['status', 'scheduled_at']),
            models.Index(fields=['kind', 'status', 'scheduled_at']),
        ]

    def __str__(self):
        return f'ScheduledBlock({self.kind}) for {self.member} at {self.scheduled_at} [{self.status}]'


class BackupEvent(models.Model):
    """Record of manual backup invocations."""
    sent_at = models.DateTimeField(default=timezone.now)
    initiated_by = models.CharField(max_length=150, blank=True)

    def __str__(self):
        return f"Backup sent at {self.sent_at} by {self.initiated_by or 'system'}"


# --- Payment audit log ---
class PaymentAuditLog(models.Model):
    # SET_NULL so delete-sublogs survive payment hard-delete (CASCADE used to wipe them).
    payment = models.ForeignKey(
        PaymentHistory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
    )
    payment_ref = models.CharField(
        max_length=32,
        blank=True,
        default='',
        db_index=True,
        help_text='Stable payment pk string retained after the payment row is deleted',
    )
    change_type = models.CharField(max_length=16)  # create/update/delete/refund
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)
    changed_by = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ['-changed_at']


class InvoiceSeries(models.Model):
    """
    Monotonic invoice / bill number counter (one row per FY key ``fy:YYYY-YY``).
    Numbers are never reused when a payment is updated or deleted.
    """
    key = models.CharField(max_length=32, unique=True, default='default')
    prefix = models.CharField(max_length=16, default='SHGF')
    next_number = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Invoice series'
        verbose_name_plural = 'Invoice series'

    def __str__(self):
        fy = self.key.split(':', 1)[-1] if self.key.startswith('fy:') else 'FY'
        return f'{self.prefix}/{fy}/N (next={self.next_number})'


class RegNoSeries(models.Model):
    """
    Monotonic member registration counter (one row per series key: A–E, NUM, UQ).
    Numbers are never reused when a member is deleted or renumbered offline.
    """
    key = models.CharField(max_length=16, unique=True)
    next_number = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Registration number series'
        verbose_name_plural = 'Registration number series'

    def __str__(self):
        return f'{self.key} (next={self.next_number})'


class MemberRegNoChangeLog(models.Model):
    """Audit trail when a member's gym registration number is reissued."""

    SOURCE_PROFILE = 'profile'
    SOURCE_RENEW = 'renew'
    SOURCE_UPGRADE = 'upgrade'
    SOURCE_CHOICES = [
        (SOURCE_PROFILE, 'Profile'),
        (SOURCE_RENEW, 'Renew / resale'),
        (SOURCE_UPGRADE, 'Upgrade'),
    ]

    member = models.ForeignKey(
        'Member',
        on_delete=models.CASCADE,
        related_name='reg_no_changes',
    )
    old_reg_no = models.CharField(max_length=20)
    new_reg_no = models.CharField(max_length=20)
    target_series = models.CharField(max_length=16)
    source = models.CharField(max_length=16, choices=SOURCE_CHOICES)
    payment = models.ForeignKey(
        'PaymentHistory',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='reg_no_reissues',
    )
    changed_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='member_reg_no_changes',
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    reason = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        ordering = ['-changed_at', '-pk']
        indexes = [
            models.Index(fields=['member', '-changed_at'], name='mem_regchg_member_dt'),
        ]

    def __str__(self):
        return f'{self.old_reg_no} → {self.new_reg_no} ({self.member_id})'


class MemberVisibilityLog(models.Model):
    """Owner vault hide / unhide trail (read only through the mobile vault)."""

    ACTION_HIDE = 'hide'
    ACTION_UNHIDE = 'unhide'
    ACTION_CHOICES = [
        (ACTION_HIDE, 'Hidden'),
        (ACTION_UNHIDE, 'Unhidden'),
    ]

    member = models.ForeignKey(
        'Member',
        on_delete=models.CASCADE,
        related_name='visibility_logs',
    )
    action = models.CharField(max_length=8, choices=ACTION_CHOICES)
    filter_used = models.CharField(max_length=64, blank=True, default='')
    changed_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='+',
    )
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-changed_at', '-pk']

    def __str__(self):
        return f'{self.action} {self.member_id} @ {self.changed_at}'


class VaultPin(models.Model):
    """Per-account mobile vault PIN and wrong-PIN lockout (owners + developer accounts)."""

    user = models.OneToOneField(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='vault_pin',
    )
    pin_hash = models.CharField(max_length=128)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Vault PIN for user {self.user_id}'


from django.db.models.signals import pre_delete
from django.dispatch import receiver


@receiver(pre_delete, sender=PaymentHistory)
def audit_payment_delete(sender, instance, **kwargs):
    try:
        PaymentAuditLog.objects.create(
            payment=instance,  # SET_NULL keeps this row after payment delete
            payment_ref=str(instance.pk),
            change_type='delete',
            before={
                'amount': str(instance.amount),
                'rem_amount': str(instance.rem_amount),
                'payment_date': instance.payment_date.isoformat() if instance.payment_date else None,
                'payment_type': instance.payment_type,
                'payment_method': instance.payment_method,
                'period_id': instance.period_id,
                'invoice_number': instance.invoice_number or '',
                'apply_taxes': bool(instance.apply_taxes),
                'cgst_amount': str(instance.cgst_amount) if instance.cgst_amount is not None else None,
                'sgst_amount': str(instance.sgst_amount) if instance.sgst_amount is not None else None,
                'member_id': instance.member_id,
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


class MemberSmsLog(models.Model):
    """Dedupe log for auto TextBee member SMS (one send per member+kind+ref_key)."""

    KIND_NEW = 'new'
    KIND_RENEW = 'renew'
    KIND_UPGRADE = 'upgrade'
    KIND_BALANCE = 'balance'
    KIND_THANK_YOU = 'thank_you'
    KIND_DUE = 'due'
    KIND_BIRTHDAY = 'birthday'
    KIND_FOLLOWUP = 'followup'
    KIND_CHOICES = (
        (KIND_NEW, 'New membership payment'),
        (KIND_RENEW, 'Renew / resale payment'),
        (KIND_UPGRADE, 'Upgrade payment'),
        (KIND_BALANCE, 'Balance / collect dues'),
        (KIND_THANK_YOU, 'Thank you for visiting'),
        (KIND_DUE, 'Membership due reminder'),
        (KIND_BIRTHDAY, 'Birthday wish'),
        (KIND_FOLLOWUP, 'Attendance follow-up reminder'),
    )

    member = models.ForeignKey(
        Member, on_delete=models.CASCADE, related_name='sms_logs'
    )
    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    ref_key = models.CharField(
        max_length=64,
        help_text='Dedupe key: payment id, membership:due, or birthday year.',
    )
    phone = models.CharField(max_length=20, blank=True, default='')
    message = models.TextField(
        blank=True,
        default='',
        help_text='Rendered SMS body as sent (GymOWl SMS Report parity).',
    )
    batch_id = models.CharField(max_length=128, blank=True, default='')
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-sent_at']
        constraints = [
            models.UniqueConstraint(
                fields=['member', 'kind', 'ref_key'],
                name='uniq_member_sms_kind_ref',
            ),
        ]
        indexes = [
            models.Index(fields=['kind', 'sent_at']),
        ]

    def __str__(self):
        return f'SMS {self.kind} → {self.member_id} ({self.ref_key})'


class MemberNotifyLog(models.Model):
    """Inspectable log for auto member SMS/email notify (success, skip, fail)."""

    CHANNEL_SMS = 'sms'
    CHANNEL_EMAIL = 'email'
    CHANNEL_OWNER_EMAIL = 'owner_email'
    CHANNEL_CHOICES = (
        (CHANNEL_SMS, 'SMS'),
        (CHANNEL_EMAIL, 'Email'),
        (CHANNEL_OWNER_EMAIL, 'Owner email'),
    )

    STATUS_QUEUED = 'queued'
    STATUS_SENT = 'sent'
    STATUS_SKIPPED = 'skipped'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = (
        (STATUS_QUEUED, 'Queued'),
        (STATUS_SENT, 'Sent'),
        (STATUS_SKIPPED, 'Skipped'),
        (STATUS_FAILED, 'Failed'),
    )

    KIND_NEW = MemberSmsLog.KIND_NEW
    KIND_RENEW = MemberSmsLog.KIND_RENEW
    KIND_UPGRADE = MemberSmsLog.KIND_UPGRADE
    KIND_BALANCE = MemberSmsLog.KIND_BALANCE
    KIND_THANK_YOU = MemberSmsLog.KIND_THANK_YOU
    KIND_DUE = MemberSmsLog.KIND_DUE
    KIND_BIRTHDAY = MemberSmsLog.KIND_BIRTHDAY
    KIND_FOLLOWUP = MemberSmsLog.KIND_FOLLOWUP
    KIND_SALE_JOB = 'sale_job'
    KIND_INVOICE = 'invoice'
    KIND_PLAN = 'plan'
    KIND_BULK = 'bulk'
    KIND_BOUNCE = 'bounce'
    KIND_DIGEST = 'digest'
    KIND_CHOICES = MemberSmsLog.KIND_CHOICES + (
        (KIND_SALE_JOB, 'Sale notify job'),
        (KIND_INVOICE, 'Invoice email'),
        (KIND_PLAN, 'Fitness plan email'),
        (KIND_BULK, 'Bulk member email'),
        (KIND_BOUNCE, 'Bounce / failed delivery'),
        (KIND_DIGEST, 'Owner expiry digest'),
    )

    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='notify_logs',
        null=True,
        blank=True,
    )
    channel = models.CharField(max_length=16, choices=CHANNEL_CHOICES)
    kind = models.CharField(max_length=32, choices=KIND_CHOICES)
    ref_key = models.CharField(max_length=64, blank=True, default='')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    recipient = models.CharField(max_length=254, blank=True, default='')
    subject = models.CharField(max_length=200, blank=True, default='')
    detail = models.TextField(blank=True, default='')
    payment_id = models.PositiveIntegerField(null=True, blank=True)
    membership_id = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['channel', 'status', 'created_at']),
            models.Index(fields=['member', 'created_at']),
            models.Index(fields=['ref_key', 'created_at']),
        ]

    def __str__(self):
        return f'Notify {self.channel}/{self.kind} {self.status} → {self.member_id}'


class InvoiceShareToken(models.Model):
    """Public, expiring token so members can view/download one invoice without login."""

    payment = models.ForeignKey(
        PaymentHistory,
        on_delete=models.CASCADE,
        related_name='share_tokens',
    )
    token = models.CharField(max_length=64, unique=True, db_index=True)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    access_count = models.PositiveIntegerField(default=0)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['payment', 'expires_at']),
        ]

    def __str__(self):
        return f'InvoiceShareToken payment={self.payment_id} …{self.token[-6:]}'

    @property
    def is_active(self) -> bool:
        from django.utils import timezone

        if self.revoked_at is not None:
            return False
        return self.expires_at >= timezone.now()


class MobileStaffToken(models.Model):
    """Opaque Bearer token for the staff member-photo Android APK."""

    user = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='mobile_staff_tokens',
    )
    key = models.CharField(max_length=64, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    vault_unlocked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'revoked_at']),
        ]

    def __str__(self):
        return f'MobileStaffToken user={self.user_id} …{self.key[-6:]}'

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None

    @classmethod
    def issue_for_user(cls, user, *, revoke_others: bool = True) -> 'MobileStaffToken':
        import secrets

        from django.utils import timezone

        if revoke_others:
            cls.objects.filter(user=user, revoked_at__isnull=True).update(
                revoked_at=timezone.now()
            )
        return cls.objects.create(user=user, key=secrets.token_urlsafe(32))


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

    JOB_GYM_OWNER = 'gym_owner'
    JOB_BRANCH_MANAGER = 'branch_manager'
    JOB_FRONT_DESK = 'front_desk'
    JOB_SALES_CONSULTANT = 'sales_consultant'
    JOB_RECEPTIONIST = 'receptionist'
    JOB_DIET_CONSULTANT = 'diet_consultant'
    JOB_PERSONAL_TRAINER = 'personal_trainer'
    JOB_GENERAL_TRAINER = 'general_trainer'
    JOB_HOUSEKEEPING = 'housekeeping'
    JOB_OTHER = 'other'
    # Backward-compat aliases (old DB values are migrated via data migration)
    JOB_TRAINER = 'personal_trainer'   # was 'trainer'
    JOB_MANAGER = 'branch_manager'     # was 'manager'

    JOB_ROLE_CHOICES = [
        (JOB_GYM_OWNER, 'Gym Owner'),
        (JOB_BRANCH_MANAGER, 'Branch Manager'),
        (JOB_FRONT_DESK, 'Front Desk'),
        (JOB_SALES_CONSULTANT, 'Sales Consultant'),
        (JOB_RECEPTIONIST, 'Receptionist'),
        (JOB_DIET_CONSULTANT, 'Diet Consultant'),
        (JOB_PERSONAL_TRAINER, 'Personal Trainer'),
        (JOB_GENERAL_TRAINER, 'General Trainer'),
        (JOB_HOUSEKEEPING, 'Housekeeping'),
        (JOB_OTHER, 'Other'),
    ]

    name = models.CharField(max_length=100)
    phone = models.CharField(max_length=20, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    # Primary role (kept for filters / legacy); synced from job_roles[0] on save.
    job_role = models.CharField(max_length=32, choices=JOB_ROLE_CHOICES, default=JOB_GENERAL_TRAINER, db_index=True)
    # All assigned roles (ordered unique slugs). Client can assign more than one.
    job_roles = models.JSONField(
        default=list,
        blank=True,
        help_text='List of job role slugs (e.g. front_desk + personal_trainer).',
    )
    activities = models.CharField(
        max_length=255,
        blank=True,
        default='',
        help_text='Optional specialties, e.g. PT, Yoga, Zumba',
    )
    # Personal details
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.TextField(blank=True, default='')
    # Emergency contact
    emergency_contact_name = models.CharField(max_length=100, blank=True, default='')
    emergency_contact_phone = models.CharField(max_length=20, blank=True, default='')
    # Employment
    joining_date = models.DateField(null=True, blank=True, help_text='Date of joining the gym')
    # Profile photo
    photo = models.ImageField(
        upload_to='employees/photos/',
        null=True, blank=True,
        help_text='Staff profile photo (legacy local; Cloudinary preferred)',
    )
    photo_cloudinary_id = models.CharField(
        max_length=255, blank=True, default='',
        help_text='Cloudinary public_id for employee profile photo',
    )
    # ID proof document (Aadhaar, PAN, etc.)
    id_proof = models.FileField(
        upload_to='employees/id_proof/',
        null=True, blank=True,
        help_text='Aadhaar / PAN / any government ID (legacy local; Cloudinary preferred)',
    )
    id_proof_cloudinary_id = models.CharField(
        max_length=255, blank=True, default='',
        help_text='Cloudinary public_id for employee ID proof document',
    )
    id_proof_filename = models.CharField(
        max_length=255, blank=True, default='',
        help_text='Original filename of ID proof (for download)',
    )
    # Demographics
    GENDER_MALE = 'M'
    GENDER_FEMALE = 'F'
    GENDER_OTHER = 'O'
    GENDER_CHOICES = [
        (GENDER_MALE, 'Male'),
        (GENDER_FEMALE, 'Female'),
        (GENDER_OTHER, 'Other'),
    ]
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, blank=True, default='')
    MARITAL_SINGLE = 'S'
    MARITAL_MARRIED = 'M'
    MARITAL_CHOICES = [
        (MARITAL_SINGLE, 'Single'),
        (MARITAL_MARRIED, 'Married'),
    ]
    marital_status = models.CharField(max_length=1, choices=MARITAL_CHOICES, blank=True, default='')
    anniversary_date = models.DateField(null=True, blank=True, help_text='Wedding anniversary (optional)')
    # GymOWl Employee Type: Full Time (no fixed windows) vs Shift Time (Shift 1/2 templates)
    EMPLOYEE_TYPE_FULL_TIME = 'full_time'
    EMPLOYEE_TYPE_SHIFT_TIME = 'shift_time'
    EMPLOYEE_TYPE_CHOICES = [
        (EMPLOYEE_TYPE_FULL_TIME, 'Full Time'),
        (EMPLOYEE_TYPE_SHIFT_TIME, 'Shift Time'),
    ]
    employee_type = models.CharField(
        max_length=16,
        choices=EMPLOYEE_TYPE_CHOICES,
        default=EMPLOYEE_TYPE_FULL_TIME,
        db_index=True,
        help_text='Full Time or Shift Time. Both may store Shift 1/2 defaults; Shift Time requires Shift 1.',
    )
    # Default shift times (template for attendance) — used when employee_type=shift_time
    shift1_in_time = models.TimeField(null=True, blank=True, help_text='Default Shift 1 start time')
    shift1_out_time = models.TimeField(null=True, blank=True, help_text='Default Shift 1 end time')
    shift2_in_time = models.TimeField(null=True, blank=True, help_text='Default Shift 2 start time (optional)')
    shift2_out_time = models.TimeField(null=True, blank=True, help_text='Default Shift 2 end time (optional)')
    is_active = models.BooleanField(
        default=False,
        db_index=True,
        help_text='When off, linked login cannot sign in. New staff start inactive until the owner Activates them.',
    )
    is_device_blocked = models.BooleanField(
        default=False,
        help_text='Software flag for Essl/device deny (Block from Essl). Owners are never blocked via UI.',
    )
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
        return f'{self.name} ({self.job_roles_display})'

    # Prefer owner as primary when present, else first selected.
    _JOB_ROLE_PRIMARY_PRIORITY = (
        JOB_GYM_OWNER,
        JOB_BRANCH_MANAGER,
        JOB_FRONT_DESK,
        JOB_SALES_CONSULTANT,
        JOB_RECEPTIONIST,
        JOB_DIET_CONSULTANT,
        JOB_PERSONAL_TRAINER,
        JOB_GENERAL_TRAINER,
        JOB_HOUSEKEEPING,
        JOB_OTHER,
    )

    @classmethod
    def normalize_job_roles(cls, roles) -> list[str]:
        """Unique valid role slugs, stable order by JOB_ROLE_CHOICES."""
        allowed = {c[0] for c in cls.JOB_ROLE_CHOICES}
        seen: set[str] = set()
        cleaned: list[str] = []
        for raw in roles or []:
            slug = (raw or '').strip()
            if slug in allowed and slug not in seen:
                seen.add(slug)
                cleaned.append(slug)
        if not cleaned:
            return [cls.JOB_GENERAL_TRAINER]
        # Stable display order matching choices
        order = {slug: i for i, (slug, _) in enumerate(cls.JOB_ROLE_CHOICES)}
        cleaned.sort(key=lambda s: order.get(s, 99))
        return cleaned

    @classmethod
    def primary_job_role(cls, roles: list[str]) -> str:
        roles = cls.normalize_job_roles(roles)
        for slug in cls._JOB_ROLE_PRIMARY_PRIORITY:
            if slug in roles:
                return slug
        return roles[0]

    def get_job_role_slugs(self) -> list[str]:
        roles = self.job_roles if isinstance(self.job_roles, list) else []
        if roles:
            return self.normalize_job_roles(roles)
        if self.job_role:
            return self.normalize_job_roles([self.job_role])
        return [self.JOB_GENERAL_TRAINER]

    def has_job_role(self, slug: str) -> bool:
        return slug in self.get_job_role_slugs()

    @property
    def job_roles_display(self) -> str:
        labels = dict(self.JOB_ROLE_CHOICES)
        return ', '.join(labels.get(s, s) for s in self.get_job_role_slugs())

    def sync_job_roles_fields(self) -> None:
        """Keep job_roles + primary job_role consistent before save."""
        roles = self.get_job_role_slugs()
        self.job_roles = roles
        self.job_role = self.primary_job_role(roles)

    def save(self, *args, **kwargs):
        self.sync_job_roles_fields()
        super().save(*args, **kwargs)

    @property
    def is_shift_time(self) -> bool:
        return self.employee_type == self.EMPLOYEE_TYPE_SHIFT_TIME

    @property
    def is_full_time(self) -> bool:
        return self.employee_type == self.EMPLOYEE_TYPE_FULL_TIME

    def expected_shift_minutes(self) -> int | None:
        """Scheduled daily minutes from Shift 1 (+ Shift 2 if set), if configured."""
        from datetime import datetime, timedelta

        total = 0
        for start, end in (
            (self.shift1_in_time, self.shift1_out_time),
            (self.shift2_in_time, self.shift2_out_time),
        ):
            if not start or not end:
                continue
            s = datetime.combine(datetime.today().date(), start)
            e = datetime.combine(datetime.today().date(), end)
            if e < s:
                e += timedelta(days=1)
            total += int((e - s).total_seconds() // 60)
        return total or None

    @property
    def is_trainer(self) -> bool:
        if not self.is_active:
            return False
        roles = self.get_job_role_slugs()
        return (
            self.JOB_PERSONAL_TRAINER in roles
            or self.JOB_GENERAL_TRAINER in roles
        )

    @classmethod
    def _job_roles_include_q(cls, *slugs: str):
        """Match any of the given role slugs in job_roles (multi-role JSON)."""
        from django.db import connection
        from django.db.models import Q

        q = Q()
        if connection.vendor == 'sqlite':
            # SQLite JSONField has no __contains; match serialized slug text.
            for slug in slugs:
                q |= Q(job_roles__icontains=f'"{slug}"')
            return q
        for slug in slugs:
            q |= Q(job_roles__contains=[slug])
        return q

    @classmethod
    def trainer_q(cls):
        """Q filter: staff with a personal or general trainer role."""
        from django.db.models import Q

        return (
            Q(job_role__in=(cls.JOB_PERSONAL_TRAINER, cls.JOB_GENERAL_TRAINER))
            | cls._job_roles_include_q(cls.JOB_PERSONAL_TRAINER, cls.JOB_GENERAL_TRAINER)
        )

    @classmethod
    def role_q(cls, slug: str):
        """Q filter: staff that have this role (primary or multi)."""
        from django.db.models import Q

        return Q(job_role=slug) | cls._job_roles_include_q(slug)

    @property
    def terminal_pin(self):
        """10-digit eSSL User ID derived from phone, or None."""
        from members.utils.phone import terminal_pin as to_terminal_pin
        try:
            return to_terminal_pin(self.phone)
        except ValueError:
            return None


class EmployeeInvite(models.Model):
    """
    Legacy desk-EXE invite tokens (kept for old links and DB rows).

    Web SSOT: owner uses Create login (email + 10-digit mobile password) and Activate.
    Pending tokens are expired when hit; accept/resend views do not provision users.
    """
    PENDING = 'pending'
    ACCEPTED = 'accepted'
    EXPIRED = 'expired'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (ACCEPTED, 'Accepted'),
        (EXPIRED, 'Expired'),
    ]

    employee = models.ForeignKey(
        Employee,
        on_delete=models.CASCADE,
        related_name='invites',
    )
    token = models.CharField(max_length=64, unique=True, db_index=True)
    login_email = models.EmailField(help_text='Email that will be used as username for login')
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=PENDING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        'auth.User', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_invites',
    )
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Employee Invite'
        verbose_name_plural = 'Employee Invites'

    def __str__(self):
        return f'Invite for {self.employee.name} ({self.status})'

    @property
    def is_expired(self):
        from django.utils import timezone
        # Tokens expire after 7 days
        return self.status == self.PENDING and (timezone.now() - self.created_at).days >= 7

    def get_invite_url(self, request=None):
        from django.urls import reverse
        path = reverse('members:employee_accept_invite', kwargs={'token': self.token})
        if request:
            return request.build_absolute_uri(path)
        from django.conf import settings
        base = getattr(settings, 'SITE_URL', 'https://app.skyhighgym.fitness')
        return f'{base}{path}'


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


class Expense(models.Model):
    """Gym operating expenses (rent, utilities, salaries, etc.)."""

    PAYMENT_METHOD_CHOICES = [
        ('CASH', 'Cash'),
        ('CARD', 'Card'),
        ('UPI', 'UPI'),
        ('BANK_TRANSFER', 'Bank Transfer'),
    ]
    CATEGORY_CHOICES = [
        ('RENT', 'Rent'),
        ('UTILITIES', 'Utilities'),
        ('SALARIES', 'Salaries'),
        ('MAINTENANCE', 'Maintenance'),
        ('MARKETING', 'Marketing'),
        ('SUPPLIES', 'Supplies'),
        ('OTHER', 'Other'),
    ]

    expense_date = models.DateField(default=timezone.now, db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default='OTHER', db_index=True)
    description = models.TextField(blank=True, default='')
    payment_method = models.CharField(
        max_length=50,
        choices=PAYMENT_METHOD_CHOICES,
        default='CASH',
        blank=True,
    )
    paid_to = models.CharField(max_length=200, blank=True, default='', help_text='Vendor or payee name')
    created_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='recorded_expenses',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-expense_date', '-pk']
        verbose_name = 'Expense'
        verbose_name_plural = 'Expenses'
        indexes = [
            models.Index(fields=['expense_date', 'category'], name='expense_date_cat_idx'),
        ]

    def __str__(self):
        return f'{self.get_category_display()} ₹{self.amount} on {self.expense_date}'


class Coupon(models.Model):
    """Promo codes for membership / payment discounts (GymOWl Coupon Management)."""

    DISCOUNT_FLAT = 'flat'
    DISCOUNT_PERCENTAGE = 'percentage'
    DISCOUNT_TYPE_CHOICES = [
        (DISCOUNT_FLAT, 'Flat'),
        (DISCOUNT_PERCENTAGE, 'Percentage'),
    ]

    STATUS_ACTIVE = 'active'
    STATUS_DEACTIVATED = 'deactivated'
    STATUS_EXPIRED = 'expired'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_DEACTIVATED, 'Deactivated'),
        (STATUS_EXPIRED, 'Expired'),
    ]

    code = models.CharField(max_length=64, unique=True, db_index=True)
    description = models.CharField(max_length=255, blank=True, default='')
    discount_type = models.CharField(
        max_length=16,
        choices=DISCOUNT_TYPE_CHOICES,
        default=DISCOUNT_FLAT,
        db_index=True,
    )
    value = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        help_text='Flat ₹ amount or percentage (0–100)',
    )
    max_redemptions = models.PositiveIntegerField(
        default=1,
        help_text='Maximum times this coupon can be used',
    )
    valid_until = models.DateField(db_index=True)
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_ACTIVE,
        db_index=True,
    )
    created_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_coupons',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        verbose_name = 'Coupon'
        verbose_name_plural = 'Coupons'

    def __str__(self):
        return self.code

    def refresh_expired_status(self, *, save=True):
        """Mark expired when past valid_until while still active."""
        today = timezone.now().date()
        if self.status == self.STATUS_ACTIVE and self.valid_until < today:
            self.status = self.STATUS_EXPIRED
            if save:
                self.save(update_fields=['status', 'updated_at'])
            return True
        return False

    def redemption_count(self) -> int:
        return PaymentHistory.objects.filter(coupon=self, refers_to__isnull=True).count()

    def remaining_redemptions(self) -> int:
        return max(int(self.max_redemptions) - self.redemption_count(), 0)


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


class MemberReportCard(models.Model):
    """Dated body-composition / circumference snapshot (GymOWl Member Report Card)."""

    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='report_cards',
    )
    recorded_on = models.DateField(db_index=True)
    age = models.PositiveSmallIntegerField()
    height_cm = models.DecimalField(max_digits=5, decimal_places=1)
    weight_kg = models.DecimalField(max_digits=5, decimal_places=1)
    skeletal_muscles = models.DecimalField(max_digits=6, decimal_places=2)
    body_fat_percent = models.DecimalField(max_digits=5, decimal_places=2)
    visceral_fat = models.DecimalField(max_digits=5, decimal_places=2)
    bmi = models.DecimalField(max_digits=5, decimal_places=2)
    # Circumferences stored in centimetres
    left_thigh_cm = models.DecimalField(max_digits=6, decimal_places=2)
    right_thigh_cm = models.DecimalField(max_digits=6, decimal_places=2)
    shoulder_cm = models.DecimalField(max_digits=6, decimal_places=2)
    left_bicep_cm = models.DecimalField(max_digits=6, decimal_places=2)
    right_bicep_cm = models.DecimalField(max_digits=6, decimal_places=2)
    left_calf_cm = models.DecimalField(max_digits=6, decimal_places=2)
    right_calf_cm = models.DecimalField(max_digits=6, decimal_places=2)
    left_forearm_cm = models.DecimalField(max_digits=6, decimal_places=2)
    right_forearm_cm = models.DecimalField(max_digits=6, decimal_places=2)
    chest_cm = models.DecimalField(max_digits=6, decimal_places=2)
    hips_cm = models.DecimalField(max_digits=6, decimal_places=2, help_text='Glutes')
    waist_cm = models.DecimalField(max_digits=6, decimal_places=2)
    neck_cm = models.DecimalField(max_digits=6, decimal_places=2)
    back_cm = models.DecimalField(max_digits=6, decimal_places=2)
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='created_report_cards',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-recorded_on', '-pk']
        verbose_name = 'Member report card'
        verbose_name_plural = 'Member report cards'
        indexes = [
            models.Index(fields=['member', '-recorded_on'], name='mrc_member_date_idx'),
        ]

    def __str__(self):
        return f'Report card {self.member} on {self.recorded_on}'

    @staticmethod
    def compute_bmi(height_cm, weight_kg):
        from decimal import Decimal, ROUND_HALF_UP

        try:
            h = Decimal(str(height_cm))
            w = Decimal(str(weight_kg))
        except Exception:
            return None
        if h <= 0 or w <= 0:
            return None
        metres = h / Decimal('100')
        bmi = w / (metres * metres)
        return bmi.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

    def member_card_number(self) -> int:
        """1-based sequence among this member's cards by recorded_on, pk."""
        earlier = (
            MemberReportCard.objects.filter(member_id=self.member_id)
            .filter(
                models.Q(recorded_on__lt=self.recorded_on)
                | models.Q(recorded_on=self.recorded_on, pk__lte=self.pk)
            )
            .count()
        )
        return earlier

    def previous_card(self):
        return (
            MemberReportCard.objects.filter(member_id=self.member_id)
            .filter(
                models.Q(recorded_on__lt=self.recorded_on)
                | models.Q(recorded_on=self.recorded_on, pk__lt=self.pk)
            )
            .order_by('-recorded_on', '-pk')
            .first()
        )


class MemberPlan(models.Model):
    """Saved AI-assisted workout or diet plan for a member."""

    KIND_WORKOUT = 'workout'
    KIND_DIET = 'diet'
    KIND_COMBINED = 'combined'  # legacy rows only (pre-split generate)
    KIND_CHOICES = [
        (KIND_WORKOUT, 'Workout'),
        (KIND_DIET, 'Diet'),
        (KIND_COMBINED, 'Combined (legacy)'),
    ]

    member = models.ForeignKey(
        Member,
        on_delete=models.CASCADE,
        related_name='plans',
    )
    kind = models.CharField(
        max_length=16,
        choices=KIND_CHOICES,
        default=KIND_COMBINED,
        db_index=True,
        help_text='workout / diet for new generates; combined = legacy',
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
        help_text='Structured plan content (workout and/or diet keys)',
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
        return f'{self.get_kind_display()} plan for {self.member.name} ({self.created_at:%Y-%m-%d})'

    @property
    def is_workout(self) -> bool:
        return self.kind in (self.KIND_WORKOUT, self.KIND_COMBINED)

    @property
    def is_diet(self) -> bool:
        return self.kind in (self.KIND_DIET, self.KIND_COMBINED)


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
        help_text='Upstream punch idempotency key (optional)',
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

    all_objects = models.Manager()
    objects = VisibleMemberChildManager()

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

    all_objects = models.Manager()
    objects = VisibleMemberChildManager()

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


class MemberNote(models.Model):
    """Staff remark on a member profile (GymOWl Member Notes)."""

    member = models.ForeignKey('Member', on_delete=models.CASCADE, related_name='profile_notes')
    remark = models.TextField()
    created_by = models.ForeignKey(
        'auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='member_notes_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']

    def __str__(self):
        return f'Note #{self.pk} for {self.member_id}'


class MemberFollowUp(models.Model):
    """Member-scoped follow-up (GymOWl Follow Ups). Also written by the CRM queue."""

    KIND_RENEWAL = 'renewal'
    KIND_BIRTHDAY = 'birthday'
    KIND_EXPIRED = 'expired'
    KIND_GENERAL = 'general'
    KIND_CHOICES = [
        (KIND_RENEWAL, 'Renewal'),
        (KIND_BIRTHDAY, 'Birthday'),
        (KIND_EXPIRED, 'Expired'),
        (KIND_GENERAL, 'General'),
    ]
    STATUS_PENDING = 'pending'
    STATUS_DONE = 'done'
    STATUS_CHOICES = [(STATUS_PENDING, 'Pending'), (STATUS_DONE, 'Done')]

    member = models.ForeignKey('Member', on_delete=models.CASCADE, related_name='profile_follow_ups')
    membership = models.ForeignKey(
        'MemberMembership', null=True, blank=True, on_delete=models.SET_NULL, related_name='follow_ups',
    )
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=KIND_GENERAL)
    scheduled_on = models.DateTimeField()
    assigned_trainer = models.ForeignKey(
        'Employee', null=True, blank=True, on_delete=models.SET_NULL, related_name='member_follow_ups',
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    response = models.CharField(max_length=200, blank=True, default='')
    remarks = models.TextField(blank=True, default='')
    convertibility = models.CharField(max_length=10, blank=True, default='')
    created_by = models.ForeignKey(
        'auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='member_follow_ups_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-scheduled_on', '-pk']

    def __str__(self):
        return f'Follow-up #{self.pk} ({self.kind}) for {self.member_id}'


class MemberDocument(models.Model):
    """Uploaded member document slot (GymOWl Upload Documents)."""

    TYPE_AADHAAR = 'aadhaar'
    TYPE_COVID = 'covid'
    TYPE_CHOICES = [
        (TYPE_AADHAAR, 'Aadhar Card'),
        (TYPE_COVID, 'Covid Vaccination'),
    ]

    member = models.ForeignKey('Member', on_delete=models.CASCADE, related_name='documents')
    doc_type = models.CharField(max_length=20, choices=TYPE_CHOICES)
    file = models.FileField(upload_to='members/documents/', blank=True, null=True)
    cloudinary_id = models.CharField(max_length=255, blank=True, default='')
    cloudinary_resource_type = models.CharField(max_length=10, blank=True, default='')
    filename = models.CharField(max_length=255, blank=True, default='')
    uploaded_by = models.ForeignKey(
        'auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='member_documents_uploaded',
    )
    uploaded_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['member', 'doc_type'], name='uniq_member_document_slot'),
        ]

    def __str__(self):
        return f'{self.get_doc_type_display()} for {self.member_id}'


class OwnerEventLog(models.Model):
    """Durable owner-visible log for login, OTP, and SMS outcomes."""

    KIND_LOGIN = 'login'
    KIND_OTP = 'otp'
    KIND_SMS = 'sms'
    KIND_CHOICES = (
        (KIND_LOGIN, 'Login'),
        (KIND_OTP, 'OTP'),
        (KIND_SMS, 'SMS'),
    )

    EVENT_LOGIN = 'login'
    EVENT_LOGOUT = 'logout'
    EVENT_OTP_ISSUED = 'otp_issued'
    EVENT_OTP_VERIFIED = 'otp_verified'
    EVENT_OTP_FAILED = 'otp_failed'
    EVENT_OTP_EXPIRED = 'otp_expired'
    EVENT_SMS_SENT = 'sms_sent'
    EVENT_SMS_SKIPPED = 'sms_skipped'
    EVENT_SMS_FAILED = 'sms_failed'

    STATUS_INFO = 'info'
    STATUS_SENT = 'sent'
    STATUS_SKIPPED = 'skipped'
    STATUS_FAILED = 'failed'
    STATUS_VERIFIED = 'verified'
    STATUS_EXPIRED = 'expired'

    SURFACE_WEB = 'web'
    SURFACE_MOBILE = 'mobile'

    kind = models.CharField(max_length=16, choices=KIND_CHOICES)
    event = models.CharField(max_length=24)
    status = models.CharField(max_length=16, default=STATUS_INFO)
    title = models.CharField(max_length=200)
    detail = models.TextField(blank=True, default='')
    actor = models.ForeignKey(
        'auth.User',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='owner_event_logs',
    )
    member = models.ForeignKey(
        'Member',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='owner_event_logs',
    )
    surface = models.CharField(max_length=16, blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(blank=True, default='')
    source_key = models.CharField(max_length=96, blank=True, default='', db_index=True)
    otp_purpose = models.CharField(max_length=24, blank=True, default='')
    otp_code = models.CharField(max_length=12, blank=True, default='')
    otp_consumed_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']
        indexes = [
            models.Index(fields=['kind', 'created_at']),
            models.Index(fields=['event', 'created_at']),
            models.Index(fields=['otp_purpose', 'created_at']),
        ]

    def __str__(self):
        return f'{self.kind}/{self.event} {self.title}'

    def otp_is_live(self) -> bool:
        if self.kind != self.KIND_OTP or not self.otp_code:
            return False
        if self.otp_consumed_at:
            return False
        if self.expires_at and timezone.now() >= self.expires_at:
            return False
        return True


class OwnerNotification(models.Model):
    """Per-recipient inbox row for the owner/developer mobile bell."""

    recipient = models.ForeignKey(
        'auth.User',
        on_delete=models.CASCADE,
        related_name='owner_notifications',
    )
    event = models.ForeignKey(
        OwnerEventLog,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['recipient', 'event'],
                name='uniq_owner_notification_recipient_event',
            ),
        ]
        indexes = [
            models.Index(fields=['recipient', 'read_at', 'created_at']),
        ]

    def __str__(self):
        return f'OwnerNotification {self.recipient_id} event={self.event_id}'
