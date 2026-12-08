"""
Unauthenticated invoice share: HTML view + PDF download via SSOT invoice builders.
"""
from __future__ import annotations

import logging

from django.http import HttpResponse, HttpResponseNotFound
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_GET

from members.utils.invoice_share import record_invoice_share_access, resolve_invoice_share

logger = logging.getLogger(__name__)

_INVALID_HTML = (
    '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    '<title>Link unavailable</title></head><body style="font-family:sans-serif;'
    'max-width:28rem;margin:3rem auto;padding:0 1rem;color:#222">'
    '<h1 style="font-size:1.25rem">Link expired or invalid</h1>'
    '<p>This invoice link is no longer available. Please contact the gym.</p>'
    '</body></html>'
)


def _invalid() -> HttpResponseNotFound:
    return HttpResponseNotFound(_INVALID_HTML, content_type='text/html; charset=utf-8')


@require_GET
def invoice_share_view(request, token: str):
    share = resolve_invoice_share(token)
    if share is None:
        return _invalid()

    from members.views import _build_invoice_context

    payment = share.payment
    invoice_data = _build_invoice_context(payment, 'issued')
    invoice_data['for_email'] = False
    invoice_data['show_comment'] = True
    invoice_data['hide_comment'] = False
    invoice_data['pdf_url'] = reverse('invoice_share_pdf', kwargs={'token': share.token})
    invoice_data['is_public_share'] = True

    record_invoice_share_access(share)
    return render(request, 'members/invoice_public.html', invoice_data)


@require_GET
def invoice_share_pdf(request, token: str):
    share = resolve_invoice_share(token)
    if share is None:
        return _invalid()

    from members.utils.invoice_pdf import invoice_html_to_pdf
    from members.views import _build_invoice_context

    payment = share.payment
    invoice_data = _build_invoice_context(payment, 'issued')
    invoice_data['for_email'] = True
    invoice_data['show_comment'] = True
    invoice_data['hide_comment'] = False

    try:
        html_content = render_to_string('members/invoice_email.html', invoice_data, request=request)
        pdf_bytes = invoice_html_to_pdf(html_content)
    except Exception:
        logger.exception('Public invoice PDF failed payment=%s', getattr(payment, 'pk', None))
        return _invalid()

    record_invoice_share_access(share)
    bill = (invoice_data.get('bill_no') or payment.pk)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="invoice-{bill}.pdf"'
    return response
