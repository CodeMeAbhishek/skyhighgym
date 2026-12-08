"""URL routes for staff member-photo mobile API (/api/mobile/)."""
from django.urls import path

from members import mobile_api

app_name = 'mobile_api'

urlpatterns = [
    path('login/', mobile_api.mobile_login, name='login'),
    path('logout/', mobile_api.mobile_logout, name='logout'),
    path('me/', mobile_api.mobile_me, name='me'),
    path('members/search/', mobile_api.mobile_member_search, name='member_search'),
    path('members/<int:pk>/', mobile_api.mobile_member_detail, name='member_detail'),
    path('members/<int:pk>/photo/', mobile_api.mobile_member_photo_upload, name='member_photo'),
]
