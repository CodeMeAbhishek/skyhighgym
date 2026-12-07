"""Client-friendly flash / form messages (no JSON dumps or raw exception text)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any, Optional


# App-wide display format (matches settings.DATE_FORMAT = d-m-Y).
DISPLAY_DATE_FORMAT = '%d-%m-%Y'
DISPLAY_DATETIME_FORMAT = '%d-%m-%Y %H:%M'


def format_display_date(value: Any, *, fallback: str = '') -> str:
    """Format a date/datetime for client-facing UI as DD-MM-YYYY.

    Accepts date, datetime, or ISO-ish strings. Returns ``fallback`` when empty/unparseable.
    """
    if value is None or value == '':
        return fallback
    if isinstance(value, datetime):
        return value.strftime(DISPLAY_DATE_FORMAT)
    if isinstance(value, date):
        return value.strftime(DISPLAY_DATE_FORMAT)
    text = str(value).strip()
    if not text:
        return fallback
    # Already DD-MM-YYYY (or with time)
    if re.match(r'^\d{2}-\d{2}-\d{4}', text):
        return text[:10]
    # ISO YYYY-MM-DD / YYYY-MM-DDTHH:MM
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', text)
    if m:
        return f'{m.group(3)}-{m.group(2)}-{m.group(1)}'
    try:
        parsed = datetime.fromisoformat(text.replace('Z', '+00:00'))
        return parsed.strftime(DISPLAY_DATE_FORMAT)
    except (TypeError, ValueError):
        return text


# Prefer these over Django's default “This field is required.” when the field is clear.
FIELD_REQUIRED_HINTS = {
    'program_selection': 'Please select General Programme or Personal Programme.',
    'package': 'Please choose a membership package.',
    'pp_package': 'Please choose a Personal Programme package.',
    'plan': 'Please choose a membership package.',
    'pp_plan': 'Please choose a Personal Programme package.',
    'amount': 'Please enter the payment amount.',
    'pp_amount': 'Please enter the Personal Programme payment amount.',
    'payment_method': 'Please select a payment method.',
    'pp_payment_method': 'Please select a Personal Programme payment method.',
    'renewal_start_date': 'Please select a renewal start date.',
    'renewal_end_date': 'Please check the renewal end date.',
    'membership_start_date': 'Please select a start date.',
    'membership_end_date': 'Please check the end date.',
    'pp_start_date': 'Please select a Personal Programme start date.',
    'pp_end_date': 'Please check the Personal Programme end date.',
    'name': 'Please enter the member name.',
    'phone': 'Please enter a valid 10-digit mobile number.',
    'confirm_device_mapping': 'Please confirm the door PIN link to continue.',
}


_TECHNICAL_PATTERNS = (
    re.compile(r'Traceback \(most recent call last\)', re.I),
    re.compile(r'File "[^"]+", line \d+', re.I),
    re.compile(r'\b(IntegrityError|OperationalError|DataError|ProgrammingError|DoesNotExist)\b'),
    re.compile(r'\b(NULL constraint|UNIQUE constraint|FOREIGN KEY|NOT NULL)\b', re.I),
    re.compile(r'^\{["\'].*["\']:\s*\['),  # dict/json-looking dumps
)


def _field_label(form, field_name: str) -> str:
    if field_name == '__all__':
        return ''
    field = getattr(form, 'fields', {}).get(field_name)
    if field is not None and getattr(field, 'label', None):
        return str(field.label).strip()
    return field_name.replace('_', ' ').strip().capitalize()


def _clean_error_text(text: Any) -> str:
    msg = ' '.join(str(text or '').split()).strip()
    # Strip wrapping quotes often seen in ErrorList reprs
    if (msg.startswith('"') and msg.endswith('"')) or (msg.startswith("'") and msg.endswith("'")):
        msg = msg[1:-1]
    return msg


def friendly_form_errors(form, *, max_items: int = 5) -> str:
    """
    Turn form.errors into a short, client-readable sentence list.
    Never returns JSON or raw field-name dumps.
    """
    if not form or not getattr(form, 'errors', None):
        return 'Please check the form and try again.'

    parts: list[str] = []
    for field_name, errors in form.errors.items():
        error_list = errors if isinstance(errors, (list, tuple)) else [errors]
        for err in error_list:
            text = _clean_error_text(err)
            if not text:
                continue
            low = text.lower()
            if field_name != '__all__' and (
                'required' in low or low == 'this field is required.'
            ):
                hint = FIELD_REQUIRED_HINTS.get(field_name)
                if hint:
                    parts.append(hint)
                    continue
                label = _field_label(form, field_name)
                parts.append(f'Please fill in {label}.' if label else 'Please fill in the required fields.')
                continue
            if field_name == '__all__':
                parts.append(text)
            else:
                label = _field_label(form, field_name)
                # Avoid "Name: Please enter the member name." duplication
                if label and label.lower() not in low:
                    parts.append(f'{label}: {text}')
                else:
                    parts.append(text)
            if len(parts) >= max_items:
                break
        if len(parts) >= max_items:
            break

    # De-dupe while preserving order
    seen = set()
    unique = []
    for p in parts:
        if p not in seen:
            seen.add(p)
            unique.append(p)

    if not unique:
        return 'Please check the highlighted fields and try again.'
    return ' '.join(unique)


def looks_technical(message: Any) -> bool:
    text = str(message or '')
    if not text:
        return False
    if text.strip().startswith('{') and ('":' in text or "':" in text):
        return True
    return any(p.search(text) for p in _TECHNICAL_PATTERNS)


def client_safe_error(
    exc: Optional[Any] = None,
    *,
    action: str = 'complete this action',
    fallback: Optional[str] = None,
) -> str:
    """
    User-facing error for unexpected exceptions.
    Keeps short ValueError messages; hides stack/DB/technical detail.
    """
    if fallback:
        default = fallback
    else:
        default = f'Could not {action}. Please check the details and try again.'

    if exc is None:
        return default

    if isinstance(exc, ValueError):
        text = _clean_error_text(exc)
        if text and not looks_technical(text) and len(text) < 220:
            return text

    text = _clean_error_text(exc)
    if text and not looks_technical(text) and len(text) < 160 and 'Error' not in type(exc).__name__:
        # Plain string-like messages that are already friendly
        if not re.search(r'\b(at 0x|line \d+|Exception|Traceback)\b', text, re.I):
            return text

    return default


def flash_form_errors(request, form, *, level: str = 'error') -> None:
    """Add a single client-friendly Django message for form validation failures."""
    from django.contrib import messages as dj_messages

    text = friendly_form_errors(form)
    sender = getattr(dj_messages, level, dj_messages.error)
    sender(request, text)
