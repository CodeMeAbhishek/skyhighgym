"""
Helpers for split payment modes (PaymentModeSplit).

A single-mode payment has no PaymentModeSplit rows; `mode_splits` is empty.
When rows exist they are the source of truth for per-mode amounts.
PaymentHistory.payment_method stays as the mode of the largest part for
backward compatibility with old screens and exports.
"""
from decimal import Decimal

from django.db import transaction

VALID_METHODS = {
    'CASH', 'CARD', 'UPI', 'BANK_TRANSFER',
    'ONLINE', 'WALLET', 'CHEQUE', 'OTHER',
}

METHOD_DISPLAY = {
    'CASH': 'Cash',
    'CARD': 'Card',
    'UPI': 'UPI',
    'BANK_TRANSFER': 'Bank Transfer',
    'ONLINE': 'Online',
    'WALLET': 'Wallet',
    'CHEQUE': 'Cheque',
    'OTHER': 'Other',
}


class SplitValidationError(ValueError):
    pass


def parse_splits(post, prefix='split', total=None):
    """
    Parse split rows from a POST dict.

    Keys: <prefix>-count, <prefix>-N-method, <prefix>-N-amount, <prefix>-N-ref

    Returns:
        None   — if split-count is absent or '0' (caller skips split logic)
        list   — cleaned [{'method', 'amount', 'ref'}, ...] on success
    Raises:
        SplitValidationError on any validation failure.
    """
    count_key = f'{prefix}-count'
    raw_count = post.get(count_key, '').strip()
    if not raw_count or raw_count == '0':
        return None

    try:
        count = int(raw_count)
    except (ValueError, TypeError):
        return None

    if count < 2:
        raise SplitValidationError('Split payment requires at least two payment modes.')

    splits = []
    for i in range(count):
        method = post.get(f'{prefix}-{i}-method', '').strip().upper()
        amount_raw = post.get(f'{prefix}-{i}-amount', '').strip()
        ref = post.get(f'{prefix}-{i}-ref', '').strip()

        if method not in VALID_METHODS:
            raise SplitValidationError(
                f'Row {i+1}: "{method}" is not a valid payment method.'
            )
        try:
            amount = Decimal(amount_raw)
        except Exception:
            raise SplitValidationError(f'Row {i+1}: amount must be a number.')
        if amount <= 0:
            raise SplitValidationError(f'Row {i+1}: amount must be greater than zero.')

        splits.append({'method': method, 'amount': amount, 'ref': ref})

    if total is not None:
        total = Decimal(str(total))
        split_sum = sum(s['amount'] for s in splits)
        if split_sum != total:
            raise SplitValidationError(
                f'Split amounts sum to ₹{split_sum} but payment total is ₹{total}.'
            )

    return splits


def save_splits(payment, splits):
    """
    Replace all existing PaymentModeSplit rows for `payment` with `splits`.

    splits — list of {'method', 'amount', 'ref'} dicts, or empty list to clear.
    Also updates payment.payment_method to the method with the largest amount.
    """
    from members.models import PaymentModeSplit

    with transaction.atomic():
        payment.mode_splits.all().delete()
        for i, s in enumerate(splits, start=1):
            PaymentModeSplit.objects.create(
                payment=payment,
                line_no=i,
                payment_method=s['method'],
                amount=s['amount'],
                upi_or_ref=s.get('ref', ''),
            )
        if splits:
            dominant = max(splits, key=lambda s: s['amount'])['method']
            if payment.payment_method != dominant:
                payment.payment_method = dominant
                payment.save(update_fields=['payment_method'])


def reconcile_split_rows_to_paid(splits, paid_amount):
    """
    Ensure edit-panel split seeds sum to PaymentHistory.amount.

    Incomplete / drifted split rows (e.g. after imports or older saves) made the
    sale calculator invent a Remaining amount even when rem_amount is 0.
    Returns a new list of dicts with amount as Decimal; empty input unchanged.
    """
    if not splits:
        return []
    paid = Decimal(str(paid_amount or 0))
    rows = []
    for s in splits:
        rows.append({
            'method': s.get('method') or s.get('payment_method') or 'OTHER',
            'amount': Decimal(str(s.get('amount') or 0)),
            'upi_or_ref': (s.get('upi_or_ref') or s.get('ref') or ''),
        })
    split_sum = sum((r['amount'] for r in rows), Decimal('0'))
    delta = paid - split_sum
    if delta == 0:
        return rows
    # Prefer topping up / trimming the largest line (dominant mode).
    target = max(rows, key=lambda r: r['amount'])
    target['amount'] = target['amount'] + delta
    if target['amount'] < 0:
        target['amount'] = Decimal('0')
    return rows


def method_amounts(payment):
    """
    Returns [(method, amount)] for every payment mode on this payment.
    Single-mode: one item from PaymentHistory.payment_method / amount.
    Split: one item per PaymentModeSplit row.
    """
    splits = list(payment.mode_splits.order_by('line_no', 'pk'))
    if splits:
        return [(s.payment_method, s.amount) for s in splits]
    return [(payment.payment_method or 'CASH', payment.amount or Decimal('0'))]


def splits_label(payment):
    """
    Human-readable label for display in lists and exports.
    Single mode: 'Cash'
    Split: 'Cash ₹500 + UPI ₹680'
    """
    pairs = method_amounts(payment)
    if len(pairs) == 1:
        return METHOD_DISPLAY.get(pairs[0][0], pairs[0][0])
    parts = [
        f'{METHOD_DISPLAY.get(m, m)} ₹{a:,.0f}'
        for m, a in pairs
    ]
    return ' + '.join(parts)


def split_tax_rows(payment):
    """
    Returns one dict per payment mode for the invoice payment log.

    Each dict: {mode, amount, amount_paid}. GST columns removed from product.
    """
    pairs = method_amounts(payment)
    rows = []
    for method, cash in pairs:
        rows.append({
            'mode': METHOD_DISPLAY.get(method, method),
            'amount': f'{cash:,.2f}',
            'amount_paid': f'{cash:,.2f}',
        })
    return rows
