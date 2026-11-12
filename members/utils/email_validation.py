"""
Open-source member email checks (format + DNS MX) via email-validator.

Does not prove a Gmail/Yahoo mailbox exists — only that the address is
well-formed and the domain accepts mail. True mailbox proof uses OTP.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EmailCheckResult:
    ok: bool
    normalized: str
    status: str  # valid | invalid | empty
    message: str
    has_mx: bool = False


def check_email_address(email: str | None, *, check_deliverability: bool = True) -> EmailCheckResult:
    """
    Validate email syntax and optionally DNS MX / A records.

    Returns a structured result suitable for AJAX and form feedback.
    """
    raw = (email or '').strip()
    if not raw:
        return EmailCheckResult(
            ok=True,
            normalized='',
            status='empty',
            message='No email entered.',
            has_mx=False,
        )

    try:
        from email_validator import EmailNotValidError, validate_email
    except ImportError:
        # Fallback: minimal syntax check if dependency missing in a broken install
        if '@' not in raw or '.' not in raw.rsplit('@', 1)[-1]:
            return EmailCheckResult(
                ok=False,
                normalized=raw,
                status='invalid',
                message='Enter a valid email address.',
                has_mx=False,
            )
        return EmailCheckResult(
            ok=True,
            normalized=raw.lower(),
            status='valid',
            message='Looks like a valid email (could not check the provider right now).',
            has_mx=False,
        )

    try:
        info = validate_email(raw, check_deliverability=check_deliverability)
        normalized = info.normalized
        has_mx = bool(getattr(info, 'mx', None)) if check_deliverability else False
        if check_deliverability:
            msg = (
                'Looks valid, and this email provider can receive mail. '
                'That still does not prove this exact inbox is real — only a confirmation code can.'
            )
        else:
            msg = 'Looks like a valid email address.'
        return EmailCheckResult(
            ok=True,
            normalized=normalized,
            status='valid',
            message=msg,
            has_mx=has_mx or (not check_deliverability),
        )
    except EmailNotValidError as exc:
        return EmailCheckResult(
            ok=False,
            normalized=raw,
            status='invalid',
            message=str(exc),
            has_mx=False,
        )
