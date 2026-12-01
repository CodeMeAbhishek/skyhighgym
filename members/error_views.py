"""
Custom error handler views for clean, branded error pages.
"""
from django.shortcuts import render


def permission_denied(request, exception=None):
    """403 — render branded Access Denied page."""
    context = {'exception': str(exception) if exception else ''}
    return render(request, '403.html', context, status=403)


def page_not_found(request, exception=None):
    """404 — render branded Page Not Found page (if 404.html exists)."""
    try:
        return render(request, '404.html', {}, status=404)
    except Exception:
        from django.views.defaults import page_not_found as default_404
        return default_404(request, exception)


def server_error(request):
    """500 — render branded Server Error page (if 500.html exists)."""
    try:
        return render(request, '500.html', {}, status=500)
    except Exception:
        from django.views.defaults import server_error as default_500
        return default_500(request)
