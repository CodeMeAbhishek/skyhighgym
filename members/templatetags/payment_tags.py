from django import template
import json
import re

register = template.Library()

@register.filter
def get_payment_for_renewal(payments, renewal_date):
    for payment in payments:
        if payment.payment_date == renewal_date:
            return payment
    return None

@register.filter
def get_payment_for_membership(payments, membership):
    """Payment for a membership — direct period link or multi-plan invoice line."""
    if membership is None:
        return None
    membership_id = getattr(membership, 'pk', None)
    for payment in payments:
        if payment.period_id == membership_id or payment.period == membership:
            return payment
    # Combo sale: one PaymentHistory, N PaymentInvoiceLine rows (shared Bill No).
    try:
        from members.models import PaymentInvoiceLine
        line = (
            PaymentInvoiceLine.objects.filter(
                period_id=membership_id,
                payment_id__in=[p.pk for p in payments],
            )
            .select_related('payment')
            .order_by('payment_id', 'line_no')
            .first()
        )
        if line:
            return line.payment
    except Exception:
        pass
    return None



@register.filter
def format_payment_notes(notes):
    """
    Render payment notes in a client-friendly way.
    Accepts plain strings or JSON notes created during imports.
    """
    if not notes:
        return ""

    # Already a dict
    data = notes
    if isinstance(notes, str):
        try:
            data = json.loads(notes)
        except Exception:
            return notes  # leave as-is

    if not isinstance(data, dict):
        return notes

    sheet = data.get("sheet")
    row_idx = data.get("row_index")
    raw = data.get("raw") or {}

    parts = []
    if sheet:
        if row_idx is not None:
            parts.append(f"Imported from {sheet} (row {row_idx})")
        else:
            parts.append(f"Imported from {sheet}")

    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is None:
                continue
            parts.append(f"{k.replace('_', ' ').title()}: {v}")
    elif raw:
        parts.append(str(raw))

    return "; ".join(parts) if parts else notes

_TERM_POINT = re.compile(r'^(\d{1,3}[.)])\s+(.*)$')


@register.filter
def invoice_terms_rows(text):
    """Split invoice terms into rows: '12. text' -> {'no': '12.', 'text': 'text'}.

    Lines without a leading number (headings, 'Note : ...') keep no=''.
    Blank lines are dropped. Lets the invoice print a hanging indent.
    """
    rows = []
    for raw in str(text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        match = _TERM_POINT.match(line)
        if match:
            rows.append({'no': match.group(1), 'text': match.group(2).strip()})
        else:
            rows.append({'no': '', 'text': line})
    return rows
