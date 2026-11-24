from django.contrib import admin

from .models import ClassBooking, GroupClass


@admin.register(GroupClass)
class GroupClassAdmin(admin.ModelAdmin):
    list_display = ('name', 'session_date', 'start_time', 'end_time', 'instructor', 'capacity', 'is_active')
    list_filter = ('is_active', 'session_date')
    search_fields = ('name', 'instructor__name')


@admin.register(ClassBooking)
class ClassBookingAdmin(admin.ModelAdmin):
    list_display = ('group_class', 'member', 'status', 'booked_at', 'booked_by')
    list_filter = ('status',)
    search_fields = ('member__name', 'member__reg_no', 'group_class__name')
