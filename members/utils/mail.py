"""
Dual email helpers.

- System / developer connection (Django EMAIL_* or Anymail HTTPS):
  login OTPs, login alerts, Excel OTPs, cloud backups, first-time setup OTPs.
- Client connection: invoices, member plans, bulk BCC, member email OTP.

On Render Free, outbound SMTP is blocked. When BREVO_API_KEY or RESEND_API_KEY
is set, both system and client mail use the HTTPS API backend. Local / EXE
keeps Gmail SMTP when no API key is configured.
"""

import logging
import time

from django.conf import settings
from django.core.mail import EmailMessage, get_connection, send_mail

logger = logging.getLogger(__name__)

# Provider-friendly BCC batch size (avoid large single BCC dumps)
BULK_BCC_BATCH_SIZE = 50
BULK_BCC_BATCH_PAUSE_SECONDS = 1.5


def email_api_configured():
    """True when Resend/Brevo HTTPS backend is active (Render-safe)."""
    return bool(getattr(settings, 'EMAIL_API_CONFIGURED', False))


def system_from_email():
    return getattr(settings, 'DEFAULT_FROM_EMAIL', None) or getattr(settings, 'EMAIL_HOST_USER', '') or ''


def client_reply_to_email():
    """Gym inbox for Reply-To when From is an API/noreply address."""
    return (
        getattr(settings, 'CLIENT_EMAIL_HOST_USER', '')
        or getattr(settings, 'STAFF_EMAIL', '')
        or ''
    )


def client_from_email():
    """
    From address for gym/member-facing mail.

    With Resend/Brevo: must be a verified-domain address (not @gmail.com).
    Without API: gym Gmail / CLIENT_DEFAULT_FROM_EMAIL.
    """
    if email_api_configured():
        api_from = (
            getattr(settings, 'CLIENT_API_FROM_EMAIL', '')
            or getattr(settings, 'DEFAULT_FROM_EMAIL', '')
            or ''
        ).strip()
        configured = (
            getattr(settings, 'CLIENT_DEFAULT_FROM_EMAIL', None)
            or getattr(settings, 'CLIENT_EMAIL_HOST_USER', '')
            or ''
        ).strip()
        # Prefer verified-domain From; never send Resend as @gmail.com
        if configured and not configured.lower().endswith('@gmail.com'):
            return configured
        return api_from or configured
    return (
        getattr(settings, 'CLIENT_DEFAULT_FROM_EMAIL', None)
        or getattr(settings, 'CLIENT_EMAIL_HOST_USER', '')
        or ''
    )


def client_email_ready():
    """True when client/invoice mail can be sent (API or SMTP credentials)."""
    if not client_from_email():
        return False
    if email_api_configured():
        return True
    return bool(getattr(settings, 'CLIENT_EMAIL_HOST_PASSWORD', ''))


def get_system_connection(**kwargs):
    """System mail connection (Anymail HTTPS API when configured, else SMTP)."""
    backend = getattr(settings, 'EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
    timeout = kwargs.pop('timeout', getattr(settings, 'EMAIL_TIMEOUT', 20))
    if 'anymail' in (backend or ''):
        # Pass timeout so Resend/Brevo HTTP calls cannot hang a Gunicorn worker.
        return get_connection(backend=backend, timeout=timeout, **kwargs)
    return get_connection(
        backend=backend,
        host=settings.EMAIL_HOST,
        port=settings.EMAIL_PORT,
        username=settings.EMAIL_HOST_USER,
        password=settings.EMAIL_HOST_PASSWORD,
        use_tls=settings.EMAIL_USE_TLS,
        timeout=timeout,
        **kwargs,
    )


def get_client_connection(**kwargs):
    """
    Client / invoice mail connection.

    Uses the same Anymail HTTPS backend as system mail when an API key is set
    (Render Free blocks SMTP). Otherwise uses CLIENT_EMAIL_* Gmail SMTP (EXE).
    """
    timeout = kwargs.pop('timeout', getattr(settings, 'EMAIL_TIMEOUT', 20))
    if email_api_configured():
        backend = getattr(settings, 'EMAIL_BACKEND', '')
        return get_connection(backend=backend, timeout=timeout, **kwargs)
    return get_connection(
        backend='django.core.mail.backends.smtp.EmailBackend',
        host=getattr(settings, 'CLIENT_EMAIL_HOST', 'smtp.gmail.com'),
        port=getattr(settings, 'CLIENT_EMAIL_PORT', 587),
        username=getattr(settings, 'CLIENT_EMAIL_HOST_USER', ''),
        password=getattr(settings, 'CLIENT_EMAIL_HOST_PASSWORD', ''),
        use_tls=getattr(settings, 'CLIENT_EMAIL_USE_TLS', True),
        timeout=timeout,
        **kwargs,
    )


def _client_reply_to_list():
    """Set Reply-To to gym Gmail when From is the API/noreply address."""
    from_addr = (client_from_email() or '').lower()
    reply = (client_reply_to_email() or '').strip()
    if reply and reply.lower() != from_addr:
        return [reply]
    return None


def gym_notify_email():
    """Gym inbox for CC copies and bounce alerts."""
    return (
        getattr(settings, 'CLIENT_EMAIL_HOST_USER', '')
        or getattr(settings, 'STAFF_EMAIL', '')
        or ''
    ).strip()


def gym_cc_list(to=None):
    """
    CC the gym Gmail on member-facing mail (successful send copies).

    Skips addresses already in To or matching From.
    """
    gym = gym_notify_email()
    if not gym:
        return []
    gym_l = gym.lower()
    from_l = (client_from_email() or '').lower()
    to_set = {str(a).strip().lower() for a in (to or []) if a}
    if gym_l == from_l or gym_l in to_set:
        return []
    return [gym]


def _apply_anymail_tracking(email, tags=None, metadata=None):
    """Attach Resend/Anymail tags + metadata when the HTTPS backend is active."""
    if not email_api_configured():
        return email
    tag_list = [str(t) for t in (tags or []) if t]
    meta = {
        str(k): str(v)
        for k, v in (metadata or {}).items()
        if v is not None and str(v) != ''
    }
    if tag_list and hasattr(email, 'tags'):
        email.tags = tag_list
    if meta and hasattr(email, 'metadata'):
        email.metadata = meta
    return email


def send_system_mail(subject, message, recipient_list, fail_silently=False, html_message=None):
    """Send plain email via developer/system backend."""
    return send_mail(
        subject=subject,
        message=message,
        from_email=system_from_email(),
        recipient_list=recipient_list,
        fail_silently=fail_silently,
        html_message=html_message,
        connection=get_system_connection(),
    )


def send_system_email_message(subject, body, to, attachments=None):
    """
    Build and send an EmailMessage via system backend.
    attachments: optional list of (filename, content, mimetype)
    """
    email = EmailMessage(
        subject=subject,
        body=body,
        from_email=system_from_email(),
        to=list(to),
        connection=get_system_connection(),
    )
    for item in attachments or []:
        email.attach(*item)
    return email.send(fail_silently=False)


def send_client_mail(subject, message, recipient_list, fail_silently=False, html_message=None):
    """Send plain email via client backend (invoices / member-facing gym mail)."""
    from django.core.mail import EmailMultiAlternatives

    email = EmailMultiAlternatives(
        subject=subject,
        body=message,
        from_email=client_from_email(),
        to=list(recipient_list),
        reply_to=_client_reply_to_list(),
        connection=get_client_connection(),
    )
    if html_message:
        email.attach_alternative(html_message, 'text/html')
    try:
        return email.send(fail_silently=fail_silently)
    except Exception:
        if fail_silently:
            return 0
        raise


def send_client_email_message(
    subject,
    body,
    to,
    attachments=None,
    bcc=None,
    cc=None,
    tags=None,
    metadata=None,
    cc_gym=False,
):
    """
    Build and send an EmailMessage via client backend (invoice / member-facing).

    cc_gym=True adds the gym Gmail as CC (skipped if already To/From).
    tags/metadata are sent to Resend when the API backend is active.
    """
    to_list = list(to)
    cc_list = list(cc or [])
    if cc_gym:
        for addr in gym_cc_list(to_list):
            if addr.lower() not in {a.lower() for a in cc_list}:
                cc_list.append(addr)

    try:
        from anymail.message import AnymailMessage
        msg_cls = AnymailMessage if email_api_configured() else EmailMessage
    except ImportError:
        msg_cls = EmailMessage

    email = msg_cls(
        subject=subject,
        body=body,
        from_email=client_from_email(),
        to=to_list,
        cc=cc_list,
        bcc=list(bcc or []),
        reply_to=_client_reply_to_list(),
        connection=get_client_connection(),
    )
    for item in attachments or []:
        email.attach(*item)
    email = _apply_anymail_tracking(email, tags=tags, metadata=metadata)
    return email.send(fail_silently=False)


def send_invoice_email(subject, body, to, attachments=None, tags=None, metadata=None):
    """Invoice mail: client backend, CC gym, optional Resend tags."""
    return send_client_email_message(
        subject,
        body,
        to,
        attachments=attachments,
        cc_gym=True,
        tags=tags or ['invoice'],
        metadata=metadata,
    )


def send_client_bcc_batches(subject, body, bcc_emails, batch_size=None, pause_seconds=None):
    """
    Send one announcement via client backend with recipients in BCC only.

    To: gym/from address (so the message has a visible recipient).
    Bcc: member emails in batches to stay under provider limits.

    Returns dict: sent_count, batch_count, failed_at_batch (1-based or None), error (str or None).
    """
    batch_size = batch_size or BULK_BCC_BATCH_SIZE
    pause_seconds = (
        BULK_BCC_BATCH_PAUSE_SECONDS if pause_seconds is None else pause_seconds
    )
    from_addr = client_from_email()
    recipients = list(bcc_emails)
    result = {
        'sent_count': 0,
        'batch_count': 0,
        'failed_at_batch': None,
        'error': None,
    }
    if not recipients:
        result['error'] = 'No members with email in this selection.'
        return result
    if not client_email_ready():
        result['error'] = (
            'Client email is not configured. On web set RESEND_API_KEY '
            '(or BREVO_API_KEY); on desk set CLIENT_EMAIL_* in .env.'
        )
        return result

    batches = [
        recipients[i:i + batch_size]
        for i in range(0, len(recipients), batch_size)
    ]
    for index, batch in enumerate(batches, start=1):
        try:
            send_client_email_message(
                subject=subject,
                body=body,
                to=[from_addr],
                bcc=batch,
            )
            result['sent_count'] += len(batch)
            result['batch_count'] = index
            if index < len(batches) and pause_seconds > 0:
                time.sleep(pause_seconds)
        except Exception as exc:
            logger.exception('Bulk BCC batch %s failed: %s', index, exc)
            result['failed_at_batch'] = index
            result['error'] = friendly_client_smtp_error(exc)
            break
    return result


def friendly_client_smtp_error(exc):
    """Staff-safe email error text (no stack traces)."""
    text = str(exc or '').lower()
    if any(token in text for token in ('authentication', 'login', 'username and password', '535', 'api key', 'unauthorized', '401', '403')):
        return 'Gym email login failed. Check Resend/Brevo API key or client app password.'
    if any(token in text for token in ('timed out', 'timeout', 'connection refused', 'name or service not known', 'network', 'unreachable')):
        return 'Could not reach mail server. On web use RESEND_API_KEY (SMTP is blocked on Render Free).'
    if 'not configured' in text:
        return 'Client email is not configured. Set RESEND_API_KEY or CLIENT_EMAIL_* in .env.'
    if any(token in text for token in ('from', 'domain', 'verified', 'validation')):
        return 'From address must be on a verified Resend/Brevo domain (not @gmail.com).'
    return 'Failed to send email. Check mail settings and try again.'
