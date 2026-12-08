"""
On the dedicated invoice share host, only /i/… (and healthz) are public.

Root and other paths get a bland 404 — never the staff login page.
"""
from __future__ import annotations

from django.http import HttpResponseNotFound

_BLAND_404 = (
    '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<title>Sky High Gym</title></head><body style="font-family:sans-serif;'
    'max-width:28rem;margin:3rem auto;padding:0 1rem;color:#222">'
    '<h1 style="font-size:1.25rem">Invoice links only</h1>'
    '<p>This site serves shared invoices from SMS. '
    'If you need help, contact the gym.</p>'
    '</body></html>'
)


class InvoiceShareHostMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from members.utils.invoice_share import invoice_share_hostname

        share_host = invoice_share_hostname()
        if share_host:
            try:
                req_host = (request.get_host() or '').split(':')[0].strip().lower()
            except Exception:
                req_host = ''
            if req_host == share_host:
                path = request.path or '/'
                if path == '/healthz' or path.startswith('/i/'):
                    return self.get_response(request)
                return HttpResponseNotFound(
                    _BLAND_404,
                    content_type='text/html; charset=utf-8',
                )
        return self.get_response(request)
