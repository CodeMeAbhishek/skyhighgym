from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import uuid


class LeadSource(models.Model):
    """Lead source categories"""
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['name']
    
    def __str__(self):
        return self.name


class LeadStatus(models.Model):
    """Lead status options"""
    name = models.CharField(max_length=50, unique=True)
    color = models.CharField(max_length=7, default='#007bff', help_text='Hex color code')
    is_final = models.BooleanField(default=False, help_text='Is this a final status?')
    order = models.IntegerField(default=0, help_text='Display order')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['order', 'name']
    
    def __str__(self):
        return self.name


class VisibleLeadManager(models.Manager):
    """Lead.objects — leads converted into an owner-hidden member stay out of CRM screens."""

    def get_queryset(self):
        return super().get_queryset().exclude(converted_to_member__is_hidden=True)


class Lead(models.Model):
    """Main lead model"""
    all_objects = models.Manager()
    objects = VisibleLeadManager()

    PRIORITY_CHOICES = [
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
        ('URGENT', 'Urgent'),
    ]

    SCORE_HOT = 'HOT'
    SCORE_WARM = 'WARM'
    SCORE_COLD = 'COLD'
    SCORE_TIER_CHOICES = [
        (SCORE_HOT, 'Hot'),
        (SCORE_WARM, 'Warm'),
        (SCORE_COLD, 'Cold'),
    ]
    
    GENDER_CHOICES = [
        ('M', 'Male'),
        ('F', 'Female'),
        ('O', 'Other'),
    ]
    
    # Lead ID
    lead_id = models.CharField(max_length=20, unique=True, blank=True, editable=False)
    # GymOWl enquiry id (numeric Enquiry No.) — used for list sort parity
    gymowl_enquiry_id = models.PositiveBigIntegerField(
        null=True,
        blank=True,
        unique=True,
        db_index=True,
        help_text='GymOWl enquiry ID when imported',
    )
    
    # Basic Information
    first_name = models.CharField(max_length=50)
    last_name = models.CharField(max_length=50)
    email = models.EmailField(blank=True, null=True)  # Allow NULL in database for existing records
    phone = models.CharField(max_length=15, blank=True)
    alternate_phone = models.CharField(max_length=15, blank=True)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, blank=True)
    age = models.IntegerField(blank=True, null=True)
    
    # Address
    address = models.TextField(blank=True)
    city = models.CharField(max_length=50, blank=True)
    pincode = models.CharField(max_length=10, blank=True)
    
    # CRM Fields
    source = models.ForeignKey(LeadSource, on_delete=models.PROTECT, related_name='leads')
    status = models.ForeignKey(LeadStatus, on_delete=models.PROTECT, related_name='leads')
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='MEDIUM')
    score_tier = models.CharField(
        max_length=10,
        choices=SCORE_TIER_CHOICES,
        default=SCORE_WARM,
        db_index=True,
        help_text='Hot / Warm / Cold pipeline score',
    )
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_leads')
    
    # Lead Details
    interested_in = models.CharField(max_length=200, blank=True, help_text='What are they interested in?')
    gym_services = models.CharField(
        max_length=200,
        blank=True,
        default='',
        help_text='Gym services of interest (GymOWl Gym Services)',
    )
    lead_type = models.CharField(
        max_length=80,
        blank=True,
        default='',
        help_text='Lead type label (Hot / Warm / Walk-in / etc.)',
    )
    budget_range = models.CharField(max_length=50, blank=True)
    preferred_time = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    # GymOWl enquiry parity — trial booking
    trial_booked = models.BooleanField(default=False, db_index=True)
    trial_confirmed = models.BooleanField(default=False)
    trial_start_date = models.DateField(null=True, blank=True)
    trial_end_date = models.DateField(null=True, blank=True)
    # Extended enquiry profile (GymOWl Add Enquiry)
    MARITAL_SINGLE = 'single'
    MARITAL_MARRIED = 'married'
    MARITAL_CHOICES = [
        ('', '---------'),
        (MARITAL_SINGLE, 'Single'),
        (MARITAL_MARRIED, 'Married'),
    ]
    marital_status = models.CharField(max_length=16, choices=MARITAL_CHOICES, blank=True, default='')
    birth_date = models.DateField(null=True, blank=True)
    anniversary_date = models.DateField(null=True, blank=True)
    occupation = models.CharField(max_length=100, blank=True, default='')
    company_name = models.CharField(max_length=120, blank=True, default='')
    emergency_contact_person = models.CharField(max_length=100, blank=True, default='')
    emergency_contact_number = models.CharField(max_length=20, blank=True, default='')
    heard_about_us = models.CharField(max_length=120, blank=True, default='')
    currently_exercising = models.BooleanField(null=True, blank=True)
    health_challenges = models.TextField(blank=True, default='')
    other_referral = models.CharField(max_length=120, blank=True, default='')
    personality_type = models.CharField(max_length=80, blank=True, default='')
    member_referral = models.CharField(
        max_length=120,
        blank=True,
        default='',
        help_text='Member/employee referral name or note',
    )
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_contacted = models.DateTimeField(blank=True, null=True)
    converted_at = models.DateTimeField(blank=True, null=True)
    
    # Conversion tracking
    converted_to_member = models.ForeignKey('members.Member', on_delete=models.SET_NULL, null=True, blank=True, related_name='converted_from_lead')
    
    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'priority']),
            models.Index(fields=['assigned_to', 'status']),
            models.Index(fields=['source', 'created_at']),
            models.Index(fields=['score_tier', 'status']),
        ]
    
    def save(self, *args, skip_score_refresh=False, **kwargs):
        if not self.lead_id:
            # Generate unique lead ID
            self.lead_id = f"L{str(uuid.uuid4())[:8].upper()}"
        if not skip_score_refresh:
            self.score_tier = self.compute_score_tier()
        super().save(*args, **kwargs)
    
    def __str__(self):
        return f"{self.full_name} ({self.lead_id})"
    
    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()
    
    @property
    def days_since_created(self):
        if not self.created_at:
            return 0
        return (timezone.now().date() - self.created_at.date()).days
    
    @property
    def days_since_last_contact(self):
        if self.last_contacted:
            return (timezone.now().date() - self.last_contacted.date()).days
        return None
    
    def is_stale(self, days=7):
        return self.days_since_created > days

    def compute_score_tier(self) -> str:
        """Derive Hot/Warm/Cold from priority, age, and contact recency."""
        if self.converted_to_member_id:
            return self.SCORE_HOT
        status_name = (getattr(self.status, 'name', '') or '').strip().lower()
        if status_name in {'lost', 'closed lost'}:
            return self.SCORE_COLD
        if self.priority in {'URGENT', 'HIGH'} and self.days_since_created <= 5:
            return self.SCORE_HOT
        if self.priority == 'URGENT':
            return self.SCORE_HOT
        stale_days = 7
        try:
            stale_days = int(CRMSettings.get_settings().stale_lead_days or 7)
        except Exception:
            pass
        if self.is_stale(stale_days) or self.priority == 'LOW':
            return self.SCORE_COLD
        if self.days_since_last_contact is not None and self.days_since_last_contact <= 2:
            return self.SCORE_HOT
        return self.SCORE_WARM


class LeadInteraction(models.Model):
    """Track all interactions with leads"""
    INTERACTION_TYPES = [
        ('CALL', 'Phone Call'),
        ('EMAIL', 'Email'),
        ('SMS', 'SMS'),
        ('WHATSAPP', 'WhatsApp'),
        ('VISIT', 'Gym Visit'),
        ('MEETING', 'Meeting'),
        ('FOLLOW_UP', 'Follow Up'),
        ('OTHER', 'Other'),
    ]
    
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='interactions')
    interaction_type = models.CharField(max_length=20, choices=INTERACTION_TYPES)
    subject = models.CharField(max_length=200)
    description = models.TextField()
    outcome = models.CharField(max_length=200, blank=True)
    next_action = models.CharField(max_length=200, blank=True)
    next_action_date = models.DateField(blank=True, null=True)
    
    # User tracking
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lead_interactions')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.lead.full_name} - {self.get_interaction_type_display()}"


class LeadTask(models.Model):
    """Tasks related to leads"""
    PRIORITY_CHOICES = [
        ('LOW', 'Low'),
        ('MEDIUM', 'Medium'),
        ('HIGH', 'High'),
        ('URGENT', 'Urgent'),
    ]
    
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('IN_PROGRESS', 'In Progress'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]
    
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='tasks')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    priority = models.CharField(max_length=10, choices=PRIORITY_CHOICES, default='MEDIUM')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    due_date = models.DateTimeField(blank=True, null=True)
    completed_at = models.DateTimeField(blank=True, null=True)
    
    # Assignment
    assigned_to = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lead_tasks')
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_lead_tasks')
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['due_date', 'priority']
    
    def __str__(self):
        return f"{self.lead.full_name} - {self.title}"
    
    @property
    def is_overdue(self):
        if self.status == 'COMPLETED':
            return False
        if self.due_date:
            return timezone.now() > self.due_date
        return False


class LeadFollowUp(models.Model):
    """Scheduled follow-ups for leads"""
    FOLLOW_UP_TYPES = [
        ('CALL', 'Call'),
        ('VISIT', 'Visit'),
        ('WHATSAPP', 'WhatsApp'),
        ('EMAIL', 'Email'),
        ('OTHER', 'Other'),
    ]
    CONVERTIBILITY_CHOICES = [
        ('HOT', 'Hot'),
        ('WARM', 'Warm'),
        ('COLD', 'Cold'),
        ('UNKNOWN', 'Unknown'),
    ]
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='follow_ups')
    scheduled_date = models.DateTimeField()
    follow_up_type = models.CharField(
        max_length=20,
        choices=FOLLOW_UP_TYPES,
        blank=True,
        default='CALL',
    )
    convertibility = models.CharField(
        max_length=20,
        choices=CONVERTIBILITY_CHOICES,
        blank=True,
        default='UNKNOWN',
    )
    allocate_to = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='allocated_follow_ups',
    )
    notes = models.TextField(blank=True)
    completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(blank=True, null=True)
    completed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='completed_follow_ups')
    
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_follow_ups')
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['scheduled_date']
    
    def __str__(self):
        return f"{self.lead.full_name} - {self.scheduled_date.strftime('%Y-%m-%d %H:%M')}"
    
    @property
    def is_due(self):
        return timezone.now() >= self.scheduled_date and not self.completed

    @property
    def is_overdue(self):
        return (not self.completed) and timezone.now() > self.scheduled_date


class LeadConversion(models.Model):
    """Track lead conversions to members"""
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name='conversions')
    converted_to_member = models.ForeignKey('members.Member', on_delete=models.CASCADE, related_name='conversions', null=True, blank=True, help_text='Temporarily nullable for migration')
    conversion_value = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True)
    conversion_date = models.DateField(default=timezone.now)
    notes = models.TextField(blank=True)
    
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lead_conversions')
    created_at = models.DateTimeField(auto_now_add=True, null=True, blank=True, help_text='Temporarily nullable for migration')
    
    class Meta:
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.lead.full_name} -> {self.converted_to_member.name}"


class CRMNote(models.Model):
    """General notes for CRM activities"""
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, null=True, blank=True, related_name='crm_notes')
    title = models.CharField(max_length=200)
    content = models.TextField()
    
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='crm_notes')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.title} - {self.lead.full_name if self.lead else 'General'}"


class CRMSettings(models.Model):
    """CRM system settings"""
    default_lead_source = models.ForeignKey(LeadSource, on_delete=models.SET_NULL, null=True, blank=True)
    default_lead_status = models.ForeignKey(LeadStatus, on_delete=models.SET_NULL, null=True, blank=True)
    auto_assign_leads = models.BooleanField(default=False)
    default_follow_up_days = models.IntegerField(default=3)
    stale_lead_days = models.IntegerField(default=7)
    email_notifications = models.BooleanField(default=True)
    task_reminders = models.BooleanField(default=True)
    last_task_reminder_sent = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Last time daily CRM task/follow-up reminder digests were sent from the app',
    )
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        verbose_name = "CRM Settings"
        verbose_name_plural = "CRM Settings"
    
    def __str__(self):
        return "CRM Settings"
    
    @classmethod
    def get_settings(cls):
        """Get or create settings instance"""
        settings, created = cls.objects.get_or_create(pk=1)
        return settings


class TrialSlot(models.Model):
    """Bookable free-trial window for prospects (leads/enquiries) — not members."""

    ACTIVITY_GENERAL = 'general'
    ACTIVITY_PT = 'pt_intro'
    ACTIVITY_GROUP = 'group_trial'
    ACTIVITY_CARDIO = 'cardio'
    ACTIVITY_OTHER = 'other'
    ACTIVITY_CHOICES = [
        (ACTIVITY_GENERAL, 'General Training'),
        (ACTIVITY_PT, 'PT intro'),
        (ACTIVITY_GROUP, 'Group class trial'),
        (ACTIVITY_CARDIO, 'Cardio / floor'),
        (ACTIVITY_OTHER, 'Other'),
    ]

    activity_type = models.CharField(
        max_length=32,
        choices=ACTIVITY_CHOICES,
        default=ACTIVITY_GENERAL,
        db_index=True,
    )
    slot_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    capacity = models.PositiveIntegerField(default=5)
    trainer = models.ForeignKey(
        'members.Employee',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='trial_slots',
        help_text='Optional trainer hosting this prospect trial',
    )
    is_active = models.BooleanField(default=True, db_index=True)
    notes = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['slot_date', 'start_time']
        verbose_name = 'Trial slot'
        verbose_name_plural = 'Trial slots'
        indexes = [
            models.Index(fields=['slot_date', 'is_active']),
        ]

    def __str__(self):
        return (
            f'{self.get_activity_type_display()} — {self.slot_date} '
            f'{self.start_time.strftime("%H:%M")}'
        )

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.end_time and self.start_time and self.end_time <= self.start_time:
            raise ValidationError({'end_time': 'End time must be after start time.'})

    @property
    def booked_count(self) -> int:
        return self.bookings.filter(
            status__in=[
                TrialBooking.STATUS_BOOKED,
                TrialBooking.STATUS_ATTENDED,
            ]
        ).count()

    @property
    def spots_left(self) -> int:
        return max(0, int(self.capacity) - self.booked_count)

    @property
    def is_full(self) -> bool:
        return self.spots_left <= 0

    @property
    def is_past(self) -> bool:
        now = timezone.localtime()
        if self.slot_date < now.date():
            return True
        if self.slot_date == now.date() and self.end_time <= now.time():
            return True
        return False


class TrialBooking(models.Model):
    """Prospect (Lead) booked into a TrialSlot — never a Member FK."""

    STATUS_BOOKED = 'booked'
    STATUS_ATTENDED = 'attended'
    STATUS_NO_SHOW = 'no_show'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_BOOKED, 'Booked'),
        (STATUS_ATTENDED, 'Attended'),
        (STATUS_NO_SHOW, 'No-show'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]
    ACTIVE_STATUSES = (STATUS_BOOKED, STATUS_ATTENDED, STATUS_NO_SHOW)

    slot = models.ForeignKey(
        TrialSlot,
        on_delete=models.CASCADE,
        related_name='bookings',
    )
    lead = models.ForeignKey(
        Lead,
        on_delete=models.CASCADE,
        related_name='trial_bookings',
        help_text='Enquiry / prospect — not an existing member',
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_BOOKED,
        db_index=True,
    )
    booked_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='trial_bookings_created',
    )
    booked_at = models.DateTimeField(auto_now_add=True)
    notes = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        ordering = ['-booked_at']
        indexes = [
            models.Index(fields=['slot', 'status']),
            models.Index(fields=['lead', 'status']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['slot', 'lead'],
                condition=~models.Q(status='cancelled'),
                name='uniq_noncancelled_trial_booking',
            ),
        ]

    def __str__(self):
        return f'{self.lead} → {self.slot} ({self.status})'