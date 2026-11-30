from django.urls import path
from . import views

app_name = 'crm'

urlpatterns = [
    # Dashboard and main views
    path('', views.lead_dashboard, name='dashboard'),
    path('analytics/', views.lead_analytics, name='analytics'),
    path('settings/', views.crm_settings, name='settings'),
    path('follow-ups/', views.follow_up_queue, name='follow_up_queue'),
    path('follow-ups/export/', views.follow_up_export, name='follow_up_export'),
    path('follow-ups/<int:follow_up_id>/response/', views.follow_up_response, name='follow_up_response'),
    path('follow-ups/<int:follow_up_id>/history/', views.follow_up_history, name='follow_up_history'),
    path('follow-ups/dismiss/', views.dismiss_synthetic_followup, name='dismiss_synthetic_followup'),
    path('follow-ups/synthetic/response/', views.synthetic_follow_up_response, name='synthetic_follow_up_response'),
    path('follow-ups/synthetic/history/', views.synthetic_follow_up_history, name='synthetic_follow_up_history'),
    path('leads/<int:pk>/edit-modal/', views.lead_edit_modal, name='lead_edit_modal'),
    path('inquiry/', views.inquiry_intake, name='inquiry_intake'),
    path('trials/', views.trial_management, name='trial_management'),
    path('trials/<int:pk>/confirm/', views.trial_confirm, name='trial_confirm'),
    path('trials/slots/', views.trial_slot_calendar, name='trial_slot_calendar'),
    path('trials/slots/add/', views.trial_slot_add, name='trial_slot_add'),
    path('trials/slots/<int:pk>/', views.trial_slot_detail, name='trial_slot_detail'),
    path('trials/slots/<int:pk>/toggle/', views.trial_slot_toggle, name='trial_slot_toggle'),
    path('trials/bookings/<int:pk>/cancel/', views.trial_booking_cancel, name='trial_booking_cancel'),

    # Lead management
    path('leads/', views.LeadListView.as_view(), name='lead_list'),
    path('leads/add/', views.LeadCreateView.as_view(), name='lead_add'),
    path('leads/new/', views.LeadCreateView.as_view(), name='lead_new'),  # Alternative URL
    path('leads/<int:pk>/', views.LeadDetailView.as_view(), name='lead_detail'),
    path('leads/<int:pk>/edit/', views.LeadUpdateView.as_view(), name='lead_edit'),
    path('leads/<int:pk>/delete/', views.LeadDeleteView.as_view(), name='lead_delete'),
    path('leads/<int:pk>/set-status/', views.set_lead_status, name='set_lead_status'),
    path('leads/bulk-assign/', views.bulk_assign_leads, name='bulk_assign_leads'),
    path('leads/<int:lead_id>/convert/', views.convert_lead, name='convert_lead'),
    path('leads/<int:lead_id>/resale/', views.lead_resale, name='lead_resale'),

    # Lead interactions
    path('leads/<int:lead_id>/interaction/', views.add_interaction, name='add_interaction'),
    path('leads/<int:lead_id>/task/', views.add_task, name='add_task'),
    path('leads/<int:lead_id>/follow-up/', views.add_follow_up, name='add_follow_up'),
    path('leads/<int:lead_id>/note/', views.add_note, name='add_note'),

    # Task and follow-up management
    path('tasks/<int:task_id>/complete/', views.complete_task, name='complete_task'),
    path('follow-ups/<int:follow_up_id>/complete/', views.complete_follow_up, name='complete_follow_up'),

    # Export
    path('export/', views.lead_export, name='lead_export'),
]
