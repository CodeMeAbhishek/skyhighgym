from django import template
import json
import re

register = template.Library()

# Fee / settlement rows never drive membership Invoice / ID-card / edit-payment CTAs.
_NON_SALE_PAYMENT_TYPES = frozenset({'FREEZE', 'TRANSFER'})


def _is_period_sale_payment(payment) -> bool:
    """True for plan sale / upgrade / resale rows (not refund, dues receipt, or fee)."""
    if payment is None:
        return False
    if getattr(payment, 'refers_to_id', None) or getattr(payment, 'clears_payment_id', None):
        return False
    ptype = (getattr(payment, 'payment_type', None) or '').upper()
    if ptype in _NON_SALE_PAYMENT_TYPES:
        return False
    return True


def latest_sale_payment_for_period(membership, payments=None):
    """Newest plan sale/upgrade payment for a membership period.

    Used by Invoice kebab CTAs, edit-membership payment prefill, and ID card
    receipt/fees so post-upgrade actions target the current bill — not the
    original 1-month sale, a dues receipt, or a refund.
    """
    if membership is None:
        return None
    membership_id = getattr(membership, 'pk', None)
    if membership_id is None:
        return None

    if payments is None:
        try:
            from members.models import PaymentHistory

            return (
                PaymentHistory.objects.filter(
                    period_id=membership_id,
                    refers_to__isnull=True,
                    clears_payment__isnull=True,
                )
                .exclude(payment_type__in=list(_NON_SALE_PAYMENT_TYPES))
                .order_by('-payment_date', '-pk')
                .first()
            )
        except Exception:
            return None

    matches = [
        p
        for p in payments
        if (
            (
                getattr(p, 'period_id', None) == membership_id
                or getattr(p, 'period', None) == membership
            )
            and _is_period_sale_payment(p)
        )
    ]
    if matches:
        # pk is monotonic for PaymentHistory; prefer it over payment_date so
        # same-day upgrade bills win over the earlier sale on that day.
        return max(matches, key=lambda p: (getattr(p, 'pk', 0) or 0))

    # Combo sale: one PaymentHistory, N PaymentInvoiceLine rows (shared Bill No).
    try:
        from members.models import PaymentInvoiceLine
    except Exception:
        return None

    payment_ids = [p.pk for p in payments if getattr(p, 'pk', None)]
    if not payment_ids:
        return None
    line = (
        PaymentInvoiceLine.objects.filter(
            period_id=membership_id,
            payment_id__in=payment_ids,
            payment__refers_to__isnull=True,
            payment__clears_payment__isnull=True,
        )
        .exclude(payment__payment_type__in=list(_NON_SALE_PAYMENT_TYPES))
        .select_related('payment')
        .order_by('-payment_id', 'line_no')
        .first()
    )
    return line.payment if line else None


@register.filter
def get_payment_for_renewal(payments, renewal_date):
    for payment in payments:
        if payment.payment_date == renewal_date:
            return payment
    return None


@register.filter
def get_payment_for_membership(payments, membership):
    """Latest sale/upgrade payment for a membership — Invoice / print CTAs."""
    return latest_sale_payment_for_period(membership, payments=payments)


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
