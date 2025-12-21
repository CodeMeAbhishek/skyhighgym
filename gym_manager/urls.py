"""
URL configuration for gym_manager project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from members import views as member_views
from django.views.generic import TemplateView
from members.views import dashboard
from members.custom_logout_view import custom_logout_view

urlpatterns = [
    path('', member_views.custom_login_view, name='landing_page'),
    path('admin/', admin.site.urls),
    path('members/', include('members.urls')),
    path('crm/', include('crm.urls')),
    path('accounts/login/', member_views.custom_login_view, name='custom_login'),
    path('logout/', custom_logout_view, name='logout'),
    path('dashboard/', dashboard, name='dashboard'),
    path('notification-demo/', TemplateView.as_view(template_name='notification_demo.html'), name='notification_demo'),
]
