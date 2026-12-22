"""URL routes for staff member-photo mobile API (/api/mobile/)."""
from django.urls import path

from members import mobile_api, mobile_notify_api, mobile_vault_api

app_name = 'mobile_api'

urlpatterns = [
    path('login/', mobile_api.mobile_login, name='login'),
    path('logout/', mobile_api.mobile_logout, name='logout'),
    path('me/', mobile_api.mobile_me, name='me'),
    path('members/search/', mobile_api.mobile_member_search, name='member_search'),
    path('members/<int:pk>/', mobile_api.mobile_member_detail, name='member_detail'),
    path('members/<int:pk>/photo/', mobile_api.mobile_member_photo_upload, name='member_photo'),
    path('staff/search/', mobile_api.mobile_staff_search, name='staff_search'),
    path('staff/<int:pk>/', mobile_api.mobile_staff_detail, name='staff_detail'),
    path('staff/<int:pk>/photo/', mobile_api.mobile_staff_photo_upload, name='staff_photo'),
    path('vault/status/', mobile_vault_api.vault_status, name='vault_status'),
    path('vault/set-pin/', mobile_vault_api.vault_set_pin, name='vault_set_pin'),
    path('vault/unlock/', mobile_vault_api.vault_unlock, name='vault_unlock'),
    path('vault/lock/', mobile_vault_api.vault_lock, name='vault_lock'),
    path('vault/candidates/', mobile_vault_api.vault_candidates, name='vault_candidates'),
    path('vault/hidden/', mobile_vault_api.vault_hidden, name='vault_hidden'),
    path('vault/hide/', mobile_vault_api.vault_hide, name='vault_hide'),
    path('vault/unhide/', mobile_vault_api.vault_unhide, name='vault_unhide'),
    path('notifications/', mobile_notify_api.notifications_list, name='notifications'),
    path('notifications/unread-count/', mobile_notify_api.notifications_unread_count, name='notifications_unread_count'),
    path('notifications/read-all/', mobile_notify_api.notifications_read_all, name='notifications_read_all'),
    path('notifications/<int:pk>/read/', mobile_notify_api.notifications_mark_read, name='notifications_mark_read'),
    path('notifications/<int:pk>/unread/', mobile_notify_api.notifications_mark_unread, name='notifications_mark_unread'),
]
