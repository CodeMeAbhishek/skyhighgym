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
from django.http import HttpResponse
from django.urls import path, include

# Custom error handlers
handler403 = 'members.error_views.permission_denied'
handler404 = 'members.error_views.page_not_found'
handler500 = 'members.error_views.server_error'
from django.conf import settings
from django.conf.urls.static import static
from members import views as member_views
from django.views.generic import TemplateView
from members.views import dashboard
from members.custom_logout_view import custom_logout_view
from members.account_setup import (
    first_time_setup_view,
    first_time_setup_otp_view,
    first_time_setup_credentials_view,
)
from members.account_recovery import (
    forgot_account_view,
    forgot_password_otp_view,
    forgot_password_reset_view,
)
from members.profile_views import profile_view, profile_verify_view
from members.resend_webhooks import resend_webhook
from members.punch_webhooks import punch_webhook
from members.adms_views import adms_punch, adms_getrequest, adms_devicecmd
from members.invoice_share_views import invoice_share_pdf, invoice_share_view


def healthz(_request):
    """Liveness probe for Render / UptimeRobot keep-alive (do not use /robots.txt)."""
    return HttpResponse('ok', content_type='text/plain')


urlpatterns = [
    path('healthz', healthz, name='healthz'),
    path('webhooks/resend/', resend_webhook, name='resend_webhook'),
    path('webhooks/punch/', punch_webhook, name='punch_webhook'),
    path('iclock/cdata.aspx', adms_punch, name='adms_punch'),
    path('iclock/getrequest.aspx', adms_getrequest, name='adms_getrequest'),
    path('iclock/devicecmd.aspx', adms_devicecmd, name='adms_devicecmd'),
    # Public invoice share (payment SMS) — no login
    path('i/<str:token>/', invoice_share_view, name='invoice_share_view'),
    path('i/<str:token>/pdf/', invoice_share_pdf, name='invoice_share_pdf'),
    path('', member_views.custom_login_view, name='landing_page'),
    path('members/', include('members.urls')),
    path('api/mobile/', include('members.mobile_urls')),
    path('crm/', include('crm.urls')),
    path('classes/', include('classes.urls')),
    path('accounts/login/', member_views.custom_login_view, name='custom_login'),
    path('accounts/setup/', first_time_setup_view, name='first_time_setup'),
    path('accounts/setup/otp/', first_time_setup_otp_view, name='first_time_setup_otp'),
    path('accounts/setup/credentials/', first_time_setup_credentials_view, name='first_time_setup_credentials'),
    path('accounts/forgot/', forgot_account_view, name='forgot_account'),
    path('accounts/forgot/otp/', forgot_password_otp_view, name='forgot_password_otp'),
    path('accounts/forgot/reset/', forgot_password_reset_view, name='forgot_password_reset'),
    path('accounts/profile/', profile_view, name='user_profile'),
    path('accounts/profile/verify/', profile_verify_view, name='user_profile_verify'),
    path('logout/', custom_logout_view, name='logout'),
    path('dashboard/', dashboard, name='dashboard'),
    path('notification-demo/', TemplateView.as_view(template_name='notification_demo.html'), name='notification_demo'),
]

# Local media (member photo cache) for desktop app / DEBUG
if getattr(settings, 'MEDIA_ROOT', None) and getattr(settings, 'MEDIA_URL', None):
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Admin: expose only in DEBUG; redirect to dashboard in production
if getattr(settings, 'DEBUG', False):
    urlpatterns += [path('admin/', admin.site.urls)]
else:
    from django.views.generic import RedirectView
    urlpatterns += [
        path('admin/', RedirectView.as_view(url='/dashboard/', permanent=False), name='admin_redirect'),
    ]
