from django.urls import path
from . import views

app_name = 'crm'

urlpatterns = [
    # Dashboard and main views
    path('', views.lead_dashboard, name='dashboard'),
    path('analytics/', views.lead_analytics, name='analytics'),
    path('settings/', views.crm_settings, name='settings'),
    path('follow-ups/', views.follow_up_queue, name='follow_up_queue'),
    path('inquiry/', views.inquiry_intake, name='inquiry_intake'),

    # Lead management
    path('leads/', views.LeadListView.as_view(), name='lead_list'),
    path('leads/add/', views.LeadCreateView.as_view(), name='lead_add'),
    path('leads/new/', views.LeadCreateView.as_view(), name='lead_new'),  # Alternative URL
    path('leads/<int:pk>/', views.LeadDetailView.as_view(), name='lead_detail'),
    path('leads/<int:pk>/edit/', views.LeadUpdateView.as_view(), name='lead_edit'),
    path('leads/<int:pk>/delete/', views.LeadDeleteView.as_view(), name='lead_delete'),
    path('leads/<int:lead_id>/convert/', views.convert_lead, name='convert_lead'),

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
