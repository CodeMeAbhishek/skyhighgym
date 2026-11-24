"""Group class schedule and member bookings (GRP-001)."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class GroupClass(models.Model):
    """A scheduled group exercise session."""

    name = models.CharField(max_length=120)
    description = models.TextField(blank=True, default='')
    instructor = models.ForeignKey(
        'members.Employee',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='group_classes',
        help_text='Trainer / instructor for this session',
    )
    session_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    capacity = models.PositiveIntegerField(default=20)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['session_date', 'start_time']
        verbose_name = 'Group class'
        verbose_name_plural = 'Group classes'
        indexes = [
            models.Index(fields=['session_date', 'is_active']),
        ]

    def __str__(self):
        return f'{self.name} — {self.session_date} {self.start_time.strftime("%H:%M")}'

    def clean(self):
        if self.end_time and self.start_time and self.end_time <= self.start_time:
            raise ValidationError({'end_time': 'End time must be after start time.'})

    @property
    def booked_count(self) -> int:
        return self.bookings.filter(status=ClassBooking.STATUS_BOOKED).count()

    @property
    def spots_left(self) -> int:
        return max(0, int(self.capacity) - self.booked_count)

    @property
    def is_full(self) -> bool:
        return self.spots_left <= 0

    @property
    def is_past(self) -> bool:
        now = timezone.localtime()
        if self.session_date < now.date():
            return True
        if self.session_date == now.date() and self.end_time <= now.time():
            return True
        return False


class ClassBooking(models.Model):
    STATUS_BOOKED = 'booked'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_BOOKED, 'Booked'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    group_class = models.ForeignKey(
        GroupClass,
        on_delete=models.CASCADE,
        related_name='bookings',
    )
    member = models.ForeignKey(
        'members.Member',
        on_delete=models.CASCADE,
        related_name='class_bookings',
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_BOOKED,
        db_index=True,
    )
    booked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='class_bookings_created',
    )
    booked_at = models.DateTimeField(auto_now_add=True)
    notes = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        ordering = ['-booked_at']
        indexes = [
            models.Index(fields=['group_class', 'status']),
        ]

    def __str__(self):
        return f'{self.member} → {self.group_class} ({self.status})'
