from django.contrib import admin
from django.utils.html import format_html
from django.urls import reverse
from django.utils.safestring import mark_safe
from .models import (
    LeadSource, LeadStatus, Lead, LeadInteraction, LeadTask,
    LeadFollowUp, LeadConversion, CRMNote, CRMSettings,
    TrialSlot, TrialBooking,
)


@admin.register(LeadSource)
class LeadSourceAdmin(admin.ModelAdmin):
    list_display = ['name', 'description', 'is_active', 'created_at']
    list_filter = ['is_active', 'created_at']
    search_fields = ['name', 'description']
    ordering = ['name']


@admin.register(LeadStatus)
class LeadStatusAdmin(admin.ModelAdmin):
    list_display = ['name', 'color_preview', 'is_final', 'order', 'created_at']
    list_filter = ['is_final', 'created_at']
    search_fields = ['name']
    ordering = ['order', 'name']
    
    def color_preview(self, obj):
        return format_html(
            '<span style="background-color: {}; color: white; padding: 2px 8px; border-radius: 3px;">{}</span>',
            obj.color,
            obj.color
        )
    color_preview.short_description = 'Color'


@admin.register(Lead)
class LeadAdmin(admin.ModelAdmin):
    list_display = [
        'lead_id', 'full_name', 'phone', 'email', 'source', 'status', 
        'priority', 'assigned_to', 'created_at', 'days_since_created'
    ]
    list_filter = [
        'status', 'priority', 'source', 'assigned_to', 'gender', 
        'created_at', 'converted_at'
    ]
    search_fields = [
        'lead_id', 'first_name', 'last_name', 'email', 'phone', 
        'alternate_phone', 'city'
    ]
    readonly_fields = ['lead_id', 'created_at', 'updated_at', 'converted_at']
    raw_id_fields = ['assigned_to', 'converted_to_member']
    date_hierarchy = 'created_at'
    ordering = ['-created_at']
    
    fieldsets = (
        ('Basic Information', {
            'fields': ('lead_id', 'first_name', 'last_name', 'email', 'phone', 'alternate_phone')
        }),
        ('Personal Details', {
            'fields': ('gender', 'age', 'address', 'city', 'pincode')
        }),
        ('Lead Management', {
            'fields': ('source', 'status', 'priority', 'assigned_to')
        }),
        ('Lead Details', {
            'fields': ('interested_in', 'budget_range', 'preferred_time', 'notes')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at', 'last_contacted', 'converted_at'),
            'classes': ('collapse',)
        }),
        ('Conversion', {
            'fields': ('converted_to_member',),
            'classes': ('collapse',)
        }),
    )
    
    def days_since_created(self, obj):
        return obj.days_since_created
    days_since_created.short_description = 'Days Since Created'


@admin.register(LeadInteraction)
class LeadInteractionAdmin(admin.ModelAdmin):
    list_display = [
        'lead', 'interaction_type', 'subject', 'created_by', 'created_at'
    ]
    list_filter = ['interaction_type', 'created_by', 'created_at']
    search_fields = ['lead__first_name', 'lead__last_name', 'subject', 'description']
    raw_id_fields = ['lead', 'created_by']
    ordering = ['-created_at']


@admin.register(LeadTask)
class LeadTaskAdmin(admin.ModelAdmin):
    list_display = [
        'lead', 'title', 'priority', 'status', 'assigned_to', 
        'due_date', 'is_overdue_display'
    ]
    list_filter = ['priority', 'status', 'assigned_to', 'created_at']
    search_fields = ['lead__first_name', 'lead__last_name', 'title', 'description']
    raw_id_fields = ['lead', 'assigned_to', 'created_by']
    ordering = ['due_date', 'priority']
    
    def is_overdue_display(self, obj):
        if obj.is_overdue:
            return format_html('<span style="color: red;">Overdue</span>')
        return 'On Time'
    is_overdue_display.short_description = 'Status'


@admin.register(LeadFollowUp)
class LeadFollowUpAdmin(admin.ModelAdmin):
    list_display = [
        'lead', 'scheduled_date', 'completed', 'completed_at', 'created_by'
    ]
    list_filter = ['completed', 'scheduled_date', 'created_by', 'created_at']
    search_fields = ['lead__first_name', 'lead__last_name', 'notes']
    raw_id_fields = ['lead', 'created_by', 'completed_by']
    ordering = ['scheduled_date']


@admin.register(LeadConversion)
class LeadConversionAdmin(admin.ModelAdmin):
    list_display = [
        'lead', 'converted_to_member', 'conversion_date', 'conversion_value', 'created_by'
    ]
    list_filter = ['conversion_date', 'created_by']
    search_fields = [
        'lead__first_name', 'lead__last_name', 
        'converted_to_member__name', 'converted_to_member__reg_no'
    ]
    raw_id_fields = ['lead', 'converted_to_member', 'created_by']
    ordering = ['-conversion_date']


@admin.register(CRMNote)
class CRMNoteAdmin(admin.ModelAdmin):
    list_display = [
        'title', 'lead', 'created_by', 'created_at'
    ]
    list_filter = ['created_by', 'created_at']
    search_fields = ['title', 'content', 'lead__first_name', 'lead__last_name']
    raw_id_fields = ['lead', 'created_by']
    ordering = ['-created_at']


@admin.register(CRMSettings)
class CRMSettingsAdmin(admin.ModelAdmin):
    list_display = ['auto_assign_leads', 'default_follow_up_days', 'stale_lead_days']
    fieldsets = (
        ('Lead Settings', {
            'fields': ('default_lead_source', 'default_lead_status', 'auto_assign_leads')
        }),
        ('Follow-up Settings', {
            'fields': ('default_follow_up_days', 'stale_lead_days')
        }),
        ('Notification Settings', {
            'fields': ('email_notifications', 'task_reminders')
        }),
    )
    
    def has_add_permission(self, request):
        # Only allow one settings instance
        return not CRMSettings.objects.exists()
    
    def has_delete_permission(self, request, obj=None):
        # Don't allow deletion of settings
        return False


@admin.register(TrialSlot)
class TrialSlotAdmin(admin.ModelAdmin):
    list_display = [
        'slot_date', 'start_time', 'end_time', 'activity_type',
        'capacity', 'trainer', 'is_active',
    ]
    list_filter = ['is_active', 'activity_type', 'slot_date']
    search_fields = ['notes']
    raw_id_fields = ['trainer']


@admin.register(TrialBooking)
class TrialBookingAdmin(admin.ModelAdmin):
    list_display = ['lead', 'slot', 'status', 'booked_at', 'booked_by']
    list_filter = ['status', 'booked_at']
    search_fields = ['lead__first_name', 'lead__last_name', 'lead__phone']
    raw_id_fields = ['lead', 'slot', 'booked_by']
