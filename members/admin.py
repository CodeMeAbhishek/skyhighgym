from django.contrib import admin
from django.http import HttpResponseRedirect
from django.contrib import messages
from django.urls import path
from .models import (
    Member,
    PaymentHistory,
    MemberMembership,
    SMTPSettings,
    UserProfile,
    MemberBodyProfile,
    MemberReportCard,
    MemberPlan,
    MemberReferralReward,
    AttendanceRecord,
    AttendanceIngestEvent,
    PunchLog,
    Device,
    DevicePinUser,
    DeviceUserMapping,
    MembershipPackage,
    Employee,
    StaffShift,
    Expense,
    Coupon,
)
from .forms import MemberMembershipAdminForm
from members import excel_utils as members_utils


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'account_type', 'credentials_configured', 'skip_login_notifications', 'updated_at')
    list_filter = ('account_type', 'credentials_configured', 'skip_login_notifications')
    search_fields = ('user__username', 'user__email')
    readonly_fields = ('created_at', 'updated_at')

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

class VisibleMembersAdminMixin:
    """Admin lists use the vault-filtered manager (hidden members stay out of /admin/)."""

    def get_queryset(self, request):
        qs = self.model.objects.all()
        ordering = self.get_ordering(request)
        if ordering:
            qs = qs.order_by(*ordering)
        return qs


@admin.register(Member)
class MemberAdmin(VisibleMembersAdminMixin, StaffRestrictedAdmin):
    list_display = ('reg_no', 'name', 'phone', 'email', 'gender', 'aadhaar_number', 'referred_by')
    list_filter = ('gender', 'memberships__membership_type', 'memberships__program_type', 'memberships__start_date', 'memberships__end_date')
    search_fields = ('reg_no', 'name', 'phone', 'email', 'aadhaar_number')
    date_hierarchy = 'memberships__start_date'
    ordering = ('-memberships__start_date',)
    raw_id_fields = ('referred_by',)
    readonly_fields = ()
    
    # Fields that staff members can edit
    staff_editable_fields = ['name', 'phone', 'email', 'gender', 'aadhaar_number', 'referred_by']
    staff_can_add = True

    def get_list_display(self, request):
        from django.conf import settings
        cols = list(self.list_display)
        if getattr(settings, 'MEMBER_PHOTOS_ENABLED', False):
            # Insert photo columns before referred_by
            if 'referred_by' in cols:
                i = cols.index('referred_by')
                cols[i:i] = ['has_photo', 'photo_thumb']
            else:
                cols.extend(['has_photo', 'photo_thumb'])
        return tuple(cols)

    def get_readonly_fields(self, request, obj=None):
        from django.conf import settings
        if getattr(settings, 'MEMBER_PHOTOS_ENABLED', False):
            return ('photo_thumb', 'photo_cloudinary_id')
        return ()

    def has_photo(self, obj):
        return bool(obj.photo_cloudinary_id)
    has_photo.boolean = True
    has_photo.short_description = 'Photo'

    def photo_thumb(self, obj):
        from members.utils.member_photos import member_photo_display_url
        url = member_photo_display_url(obj, width=96)
        if not url:
            return '—'
        from django.utils.html import format_html
        return format_html(
            '<img src="{}" alt="" style="height:48px;width:48px;object-fit:cover;border-radius:4px;" />',
            url,
        )
    photo_thumb.short_description = 'Preview'

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('memberships').select_related('referred_by')


@admin.register(AttendanceIngestEvent)
class AttendanceIngestEventAdmin(admin.ModelAdmin):
    list_display = (
        'occurred_at_device',
        'device_user_id',
        'match_state',
        'member',
        'device_sn',
        'source_event_id',
        'received_at_server',
    )
    list_filter = ('match_state', 'event_kind', 'verify_type')
    search_fields = (
        'device_user_id',
        'device_sn',
        'source_event_id',
        'raw_event_hash',
        'member__name',
        'member__reg_no',
        'member__phone',
    )
    date_hierarchy = 'occurred_at_device'
    raw_id_fields = ('device', 'member')
    readonly_fields = (
        'raw_event_hash',
        'received_at_server',
        'occurred_at_device',
        'device_user_id',
        'device_sn',
        'source_event_id',
    )
    ordering = ('-occurred_at_device',)


@admin.register(AttendanceRecord)
class AttendanceRecordAdmin(VisibleMembersAdminMixin, admin.ModelAdmin):
    list_display = ('date', 'member', 'status', 'marked_by', 'marked_at')
    list_filter = ('status', 'date')
    search_fields = ('member__name', 'member__reg_no', 'notes')
    date_hierarchy = 'date'
    raw_id_fields = ('member', 'marked_by', 'ingest_event')
    ordering = ('-date', 'member__name')


@admin.register(PunchLog)
class PunchLogAdmin(VisibleMembersAdminMixin, admin.ModelAdmin):
    list_display = (
        'punched_at',
        'pin',
        'member',
        'device_sn',
        'status',
        'verify_type',
        'source_event_id',
        'created_at',
    )
    list_filter = ('status', 'verify_type')
    search_fields = (
        'pin',
        'device_sn',
        'source_event_id',
        'member__name',
        'member__reg_no',
        'member__phone',
    )
    date_hierarchy = 'punched_at'
    raw_id_fields = ('member', 'ingest_event')
    ordering = ('-punched_at',)


@admin.register(MemberReferralReward)
class MemberReferralRewardAdmin(admin.ModelAdmin):
    list_display = ('referred_member', 'referrer', 'status', 'applied_by', 'applied_at')
    list_filter = ('status', 'applied_at')
    search_fields = (
        'referred_member__name', 'referred_member__reg_no',
        'referrer__name', 'referrer__reg_no',
    )
    readonly_fields = ('applied_at', 'extensions')
    raw_id_fields = ('referred_member', 'referrer')


@admin.register(PaymentHistory)
class PaymentHistoryAdmin(VisibleMembersAdminMixin, StaffRestrictedAdmin):
    list_display = ('member', 'payment_date', 'payment_type', 'amount', 'rem_amount', 'created_by')
    list_filter = ('payment_date', 'payment_type')
    search_fields = ('member__name', 'invoice_number', 'created_by__username')
    raw_id_fields = ('created_by',)
    date_hierarchy = 'payment_date'
    ordering = ('-payment_date',)
    staff_editable_fields = ['member', 'payment_date', 'amount', 'rem_amount', 'payment_type', 'notes']
    staff_can_add = True

@admin.register(MemberMembership)
class MemberMembershipAdmin(VisibleMembersAdminMixin, StaffRestrictedAdmin):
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
            
        success, message = members_utils.test_smtp_connection(which='client')
        if success:
            self.message_user(request, f"Client invoice SMTP test successful! {message}", messages.SUCCESS)
        else:
            self.message_user(request, f"Client invoice SMTP test failed! {message}", messages.ERROR)
        
        # Redirect back to the SMTPSettings change form
        return HttpResponseRedirect(f"../")
    
    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        # Only show test button to superusers
        extra_context["show_test_smtp_button"] = request.user.is_superuser
        return super().change_view(request, object_id, form_url, extra_context=extra_context)

@admin.register(MemberBodyProfile)
class MemberBodyProfileAdmin(admin.ModelAdmin):
    list_display = ('member', 'age', 'sex', 'goal', 'weight_kg', 'updated_at')
    search_fields = ('member__name', 'member__reg_no')
    list_filter = ('sex', 'goal', 'equipment', 'diet_preference')


@admin.register(MemberReportCard)
class MemberReportCardAdmin(admin.ModelAdmin):
    list_display = ('member', 'recorded_on', 'weight_kg', 'bmi', 'body_fat_percent', 'created_by', 'created_at')
    search_fields = ('member__name', 'member__reg_no')
    list_filter = ('recorded_on',)
    readonly_fields = ('created_at', 'updated_at')
    raw_id_fields = ('member',)


@admin.register(MemberPlan)
class MemberPlanAdmin(admin.ModelAdmin):
    list_display = ('member', 'kind', 'calories', 'protein_g', 'model_name', 'created_by', 'created_at', 'emailed_at')
    search_fields = ('member__name', 'member__reg_no')
    list_filter = ('kind', 'created_at')
    readonly_fields = ('created_at', 'body_snapshot', 'health_targets', 'plan_json')

    @admin.display(description='Model', ordering='groq_model')
    def model_name(self, obj):
        return obj.groq_model or '—'


@admin.register(MembershipPackage)
class MembershipPackageAdmin(admin.ModelAdmin):
    list_display = (
        'name',
        'category',
        'program_type',
        'duration_value',
        'duration_unit',
        'base_rate',
        'tax_rate_percent',
        'is_active',
        'sort_order',
    )
    list_filter = ('is_active', 'category', 'program_type', 'duration_unit')
    search_fields = ('name',)
    ordering = ('sort_order', 'name')


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ('serial_number', 'name', 'model', 'device_type', 'is_active', 'last_seen_at')
    list_filter = ('is_active', 'device_type')
    list_editable = ('device_type',)
    search_fields = ('serial_number', 'name', 'model')
    readonly_fields = ('created_at',)


@admin.register(DeviceUserMapping)
class DeviceUserMappingAdmin(admin.ModelAdmin):
    list_display = (
        'device_user_id',
        'member',
        'device',
        'mapping_source',
        'is_active',
        'linked_at',
    )
    list_filter = ('is_active', 'mapping_source')
    search_fields = (
        'device_user_id',
        'member__name',
        'member__reg_no',
        'member__phone',
        'device__serial_number',
    )
    raw_id_fields = ('member', 'device', 'linked_by')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(DevicePinUser)
class DevicePinUserAdmin(admin.ModelAdmin):
    list_display = ('pin', 'name', 'card_no', 'device_sn', 'matched_member', 'synced_at')
    list_filter = ('device_sn',)
    search_fields = ('pin', 'name', 'card_no')
    raw_id_fields = ('device', 'matched_member')
    readonly_fields = ('synced_at',)


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ('name', 'job_role', 'phone', 'email', 'is_active', 'updated_at')
    list_filter = ('job_role', 'is_active')
    search_fields = ('name', 'phone', 'email', 'activities')
    raw_id_fields = ('user',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(StaffShift)
class StaffShiftAdmin(admin.ModelAdmin):
    list_display = ('work_date', 'employee', 'start_time', 'end_time', 'recorded_by', 'created_at')
    list_filter = ('work_date',)
    search_fields = ('employee__name', 'notes')
    raw_id_fields = ('employee', 'recorded_by')
    date_hierarchy = 'work_date'


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ('expense_date', 'category', 'amount', 'payment_method', 'paid_to', 'created_by')
    list_filter = ('category', 'payment_method', 'expense_date')
    search_fields = ('description', 'paid_to')
    raw_id_fields = ('created_by',)
    date_hierarchy = 'expense_date'


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ('code', 'discount_type', 'value', 'max_redemptions', 'valid_until', 'status', 'created_at')
    list_filter = ('discount_type', 'status', 'valid_until')
    search_fields = ('code', 'description')
    raw_id_fields = ('created_by',)
