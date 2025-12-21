from django.urls import path
from django.contrib.auth.views import LogoutView
from .views import (
    MemberListView,
    MemberDetailView,
    MemberCreateView,
    MemberUpdateView,
    MemberDeleteView,
    dashboard,
    send_single_reminder,
    trigger_email_backup,
    renew_member,
    add_payment,
    edit_payment,
    delete_payment,
    add_refund,
    edit_membership,
    convert_membership,
    transfer_membership,
    delete_membership,
    audit_dashboard,
    audit_log_view,
    activity_log_view,
    role_management,
    user_roles,
    generate_invoice,
    request_otp_for_excel_download,
    verify_otp_and_download_excel,
    excel_options_form,
    download_excel_with_options,
)
from .custom_login_view import custom_login_view

app_name = 'members'

urlpatterns = [
    path('', MemberListView.as_view(), name='member_list'),
    path('active/', MemberListView.as_view(extra_context={'page_type': 'active'}), name='active_members'),
    path('renewal/', MemberListView.as_view(extra_context={'page_type': 'renewal'}), name='renewal_members'),
    path('expired/', MemberListView.as_view(extra_context={'page_type': 'expired'}), name='expired_members'),
    path('incomplete/', MemberListView.as_view(extra_context={'page_type': 'outstanding'}), name='incomplete_info_members'),
    path('<int:pk>/', MemberDetailView.as_view(), name='member_detail'),
    path('add/', MemberCreateView.as_view(), name='member_add'),
    path('<int:pk>/edit/', MemberUpdateView.as_view(), name='member_edit'),
    path('<int:pk>/delete/', MemberDeleteView.as_view(), name='member_delete'),

    path('dashboard/', dashboard, name='dashboard'),
    path('download-excel/', request_otp_for_excel_download, name='download_excel'),
    path('verify-otp-download/', verify_otp_and_download_excel, name='verify_otp_and_download_excel'),
    path('excel-options/', excel_options_form, name='excel_options_form'),
    path('download-excel-with-options/', download_excel_with_options, name='download_excel_with_options'),

    path('<int:pk>/send-reminder/', send_single_reminder, name='send_single_reminder'),
    path('trigger-backup/', trigger_email_backup, name='trigger_email_backup'),
    path('<int:pk>/renew/', renew_member, name='renew_member'),

    path('<int:pk>/add-payment/', add_payment, name='add_payment'),
    path('<int:pk>/payment/<int:payment_pk>/edit/', edit_payment, name='edit_payment'),
    path('<int:pk>/payment/<int:payment_pk>/delete/', delete_payment, name='delete_payment'),
    path('<int:pk>/payment/<int:payment_pk>/refund/', add_refund, name='add_refund'),
    path('<int:pk>/payment/<int:payment_pk>/invoice/', generate_invoice, name='generate_invoice'),
    
    path('<int:pk>/membership/<int:membership_pk>/edit/', edit_membership, name='edit_membership'),
    path('<int:pk>/membership/<int:membership_pk>/convert/', convert_membership, name='convert_membership'),
    path('<int:pk>/membership/<int:membership_pk>/transfer/', transfer_membership, name='transfer_membership'),
    path('<int:pk>/membership/<int:membership_pk>/delete/', delete_membership, name='delete_membership'),
    
    path('audit/dashboard/', audit_dashboard, name='audit_dashboard'),
    path('audit/logs/', audit_log_view, name='audit_log'),
    path('audit/activities/', activity_log_view, name='activity_log'),
    path('roles/', role_management, name='role_management'),
    path('user-roles/', user_roles, name='user_roles'),

    path('login/', custom_login_view, name='custom_login'),
    path('logout/', LogoutView.as_view(next_page='/accounts/login/'), name='logout'),
]