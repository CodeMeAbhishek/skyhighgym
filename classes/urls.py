from django.urls import path

from . import views

app_name = 'classes'

urlpatterns = [
    path('', views.class_list, name='class_list'),
    path('add/', views.class_add, name='class_add'),
    path('bookings/', views.booking_list, name='booking_list'),
    path('<int:pk>/', views.class_detail, name='class_detail'),
    path('<int:pk>/edit/', views.class_edit, name='class_edit'),
    path('<int:pk>/toggle-status/', views.class_toggle_status, name='class_toggle_status'),
    path('bookings/<int:pk>/cancel/', views.booking_cancel, name='booking_cancel'),
    path('bookings/<int:pk>/status/', views.booking_set_status, name='booking_set_status'),
]
