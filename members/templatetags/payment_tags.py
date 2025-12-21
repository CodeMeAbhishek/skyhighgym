from django import template
import json

register = template.Library()

@register.filter
def get_payment_for_renewal(payments, renewal_date):
    for payment in payments:
        if payment.payment_date == renewal_date:
            return payment
    return None

@register.filter
def get_payment_for_membership(payments, membership):
    """Get the first payment associated with a specific membership."""
    for payment in payments:
        if payment.period == membership:
            return payment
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