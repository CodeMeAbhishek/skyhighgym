from django.contrib import admin
from django.http import HttpResponseRedirect
from django.contrib import messages
from django.urls import path
from .models import Member, PaymentHistory, MemberMembership, SMTPSettings
from .forms import MemberMembershipAdminForm
from members import excel_utils as members_utils

class StaffRestrictedAdmin(admin.ModelAdmin):
    """Base admin class that restricts staff permissions"""
    
    def get_readonly_fields(self, request, obj=None):
        """Make most fields read-only for staff users"""
        if not request.user.is_superuser and request.user.is_staff:
            # Get all fields from fieldsets or list them directly
            if hasattr(self, 'staff_editable_fields'):
                # Only fields in staff_editable_fields will be editable, rest are read-only
                readonly_fields = [f.name for f in self.model._meta.fields if f.name not in self.staff_editable_fields]
                return readonly_fields
            else:
                # If staff_editable_fields isn't defined, make all fields readonly
                return [f.name for f in self.model._meta.fields]
        return super().get_readonly_fields(request, obj)
    
    def has_delete_permission(self, request, obj=None):
        """Disable delete permission for staff"""
        if not request.user.is_superuser and request.user.is_staff:
            return False
        return super().has_delete_permission(request, obj)
    
    def has_add_permission(self, request):
        """Restrict staff from adding objects unless specifically allowed"""
        if not request.user.is_superuser and request.user.is_staff:
            return getattr(self, 'staff_can_add', False)
        return super().has_add_permission(request)

@admin.register(Member)
class MemberAdmin(StaffRestrictedAdmin):
    list_display = ('reg_no', 'name', 'phone', 'email')
    list_filter = ('memberships__membership_type', 'memberships__program_type', 'memberships__start_date', 'memberships__end_date')
    search_fields = ('reg_no', 'name', 'phone', 'email')
    date_hierarchy = 'memberships__start_date'
    ordering = ('-memberships__start_date',)
    
    # Fields that staff members can edit
    staff_editable_fields = ['name', 'phone', 'email']
    staff_can_add = True

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('memberships')

@admin.register(PaymentHistory)
class PaymentHistoryAdmin(StaffRestrictedAdmin):
    list_display = ('member', 'payment_date', 'payment_type', 'amount', 'rem_amount')
    list_filter = ('payment_date', 'payment_type')
    search_fields = ('member__name',)
    date_hierarchy = 'payment_date'
    ordering = ('-payment_date',)
    staff_editable_fields = ['member', 'payment_date', 'amount', 'rem_amount', 'payment_type', 'notes']
    staff_can_add = True

@admin.register(MemberMembership)
class MemberMembershipAdmin(StaffRestrictedAdmin):
    list_display = ('member', 'membership_type', 'plan', 'start_date', 'end_date')
    list_filter = ('membership_type', 'plan', 'start_date', 'end_date')
    search_fields = ('member__name', 'membership_type', 'plan')
    staff_editable_fields = ['member', 'membership_type', 'plan', 'start_date', 'end_date', 'program_type', 'notes']
    staff_can_add = True
    form = MemberMembershipAdminForm

@admin.register(SMTPSettings)
class SMTPSettingsAdmin(StaffRestrictedAdmin):
    list_display = ('email_host', 'email_port', 'email_host_user', 'admin_email')
    staff_editable_fields = []  # Staff can't edit any SMTP settings
    staff_can_add = False
    
    fieldsets = (
        ('SMTP Server Settings', {
            'fields': ('email_host', 'email_port', 'email_use_tls')
        }),
        ('Authentication', {
            'fields': ('email_host_user', 'email_host_password')
        }),
        ('Notification Settings', {
            'fields': ('admin_email',)
        }),
    )
    
    def has_add_permission(self, request):
        if not request.user.is_superuser:
            return False
        return not SMTPSettings.objects.exists()
        
    def has_delete_permission(self, request, obj=None):
        return False
    
    # Add custom view for testing SMTP settings
    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                '<int:pk>/test-smtp/',
                self.admin_site.admin_view(self.test_smtp_view),
                name='test-smtp',
            ),
        ]
        return custom_urls + urls
    
    def test_smtp_view(self, request, pk):
        # Only allow superusers to test SMTP
        if not request.user.is_superuser:
            messages.error(request, "You don't have permission to test SMTP settings.")
            return HttpResponseRedirect("../")
            
        success, message = members_utils.test_smtp_connection()
        if success:
            self.message_user(request, f"SMTP Test successful! {message}", messages.SUCCESS)
        else:
            self.message_user(request, f"SMTP Test failed! {message}", messages.ERROR)
        
        # Redirect back to the SMTPSettings change form
        return HttpResponseRedirect(f"../")
    
    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        # Only show test button to superusers
        extra_context["show_test_smtp_button"] = request.user.is_superuser
        return super().change_view(request, object_id, form_url, extra_context=extra_context)
