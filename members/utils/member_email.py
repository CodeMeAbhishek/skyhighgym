"""
Professional member notification emails (HTML + plain), domain From, gym CC.

SMS stays on GymOWl short copy in ``member_sms``. Emails use branded templates
and attach invoice PDFs for sale/renew/upgrade when a payment is available.
"""

from __future__ import annotations

import logging
from typing import Any

from django.template.loader import render_to_string

logger = logging.getLogger(__name__)

KIND_NEW = 'new'
KIND_RENEW = 'renew'
KIND_UPGRADE = 'upgrade'
KIND_BALANCE = 'balance'
KIND_THANK_YOU = 'thank_you'
KIND_DUE = 'due'
KIND_BIRTHDAY = 'birthday'


def _gym_brand() -> dict[str, str]:
    try:
        from gym_manager.brand import brand_context
        from members.models import GymProfileSettings

        b = brand_context() or {}
        profile = GymProfileSettings.load()
        return {
            'gym_name': (b.get('name') or profile.name or 'Skyhigh Gym and Fitness').strip(),
            'gym_branch': (b.get('branch') or profile.branch or '').strip(),
            'gym_contact': (b.get('contact') or profile.contact or '').strip(),
            'gym_address': (b.get('address') or profile.address or '').strip(),
        }
    except Exception:
        return {
            'gym_name': 'Skyhigh Gym and Fitness',
            'gym_branch': '',
            'gym_contact': '',
            'gym_address': '',
        }


def _copy_for_kind(kind: str, ctx: dict[str, Any]) -> dict[str, Any]:
    name = ctx.get('NAME') or 'Member'
    plan = ctx.get('PLAN') or 'Membership'
    if kind == KIND_NEW:
        return {
            'subject_title': f'Welcome to {_gym_brand()["gym_name"]}',
            'headline': 'Welcome — membership confirmed',
            'intro': (
                f'Thank you for joining us. We have received your payment of Rs. {ctx.get("AMOUNT") or "0"} '
                f'and your membership is now active.'
            ),
            'closing': 'We look forward to supporting your fitness journey.',
            'show_payment_box': True,
            'show_due_box': False,
        }
    if kind == KIND_RENEW:
        return {
            'subject_title': f'Renewal confirmed — {plan}',
            'headline': 'Membership renewal confirmed',
            'intro': (
                f'Thank you for renewing. We have received your renewal payment of Rs. {ctx.get("AMOUNT") or "0"}.'
            ),
            'closing': 'Your continued trust means a lot to us. See you at the gym.',
            'show_payment_box': True,
            'show_due_box': False,
        }
    if kind == KIND_UPGRADE:
        return {
            'subject_title': f'Upgrade confirmed — {plan}',
            'headline': 'Membership upgrade confirmed',
            'intro': (
                f'Your upgrade is complete. We have received Rs. {ctx.get("AMOUNT") or "0"} '
                f'for your upgraded membership plan.'
            ),
            'closing': 'Enjoy the upgraded benefits — our team is here if you need anything.',
            'show_payment_box': True,
            'show_due_box': False,
        }
    if kind == KIND_BALANCE:
        return {
            'subject_title': f'Balance payment received — {plan}',
            'headline': 'Balance payment confirmed',
            'intro': (
                f'Thank you. We have received your balance payment of Rs. {ctx.get("AMOUNT") or "0"} '
                f'toward your membership.'
            ),
            'closing': 'Your account has been updated. See you at the gym.',
            'show_payment_box': True,
            'show_due_box': False,
        }
    if kind == KIND_THANK_YOU:
        contact = (ctx.get('GYM_PHONE') or _gym_brand()['gym_contact'] or '').strip()
        contact_bit = f', call us on {contact}' if contact else ', visit the front desk'
        return {
            'subject_title': f'Thank you for visiting {_gym_brand()["gym_name"]}',
            'headline': 'Thank you for visiting',
            'intro': f'It was a pleasure having you with us. For any information{contact_bit}.',
            'closing': 'We hope to see you again soon.',
            'show_payment_box': False,
            'show_due_box': False,
        }
    if kind == KIND_DUE:
        duration = (ctx.get('DURATION') or '').strip()
        due = ctx.get('DUE_DATE') or ctx.get('END') or 'the due date'
        duration_bit = f' ({duration})' if duration else ''
        return {
            'subject_title': f'Membership due reminder — {plan}',
            'headline': 'Membership due reminder',
            'intro': f'Your {plan} membership{duration_bit} will be due on {due}.',
            'closing': (
                'Please connect with the front desk to renew. '
                'You can ignore this message if you have already renewed.'
            ),
            'show_payment_box': False,
            'show_due_box': True,
        }
    if kind == KIND_BIRTHDAY:
        return {
            'subject_title': f'Happy Birthday from {_gym_brand()["gym_name"]}',
            'headline': 'Happy Birthday!',
            'intro': (
                f'Wishing you a wonderful birthday and a strong year ahead. '
                f'From everyone at {_gym_brand()["gym_name"]}.'
            ),
            'closing': 'Come celebrate your day with a great workout!',
            'show_payment_box': False,
            'show_due_box': False,
        }
    return {
        'subject_title': _gym_brand()['gym_name'],
        'headline': 'Notification',
        'intro': f'Hello {name}.',
        'closing': 'Thank you.',
        'show_payment_box': False,
        'show_due_box': False,
    }


def build_member_notify_context(kind: str, ctx: dict[str, Any], *, invoice_attached: bool = False) -> dict[str, Any]:
    brand = _gym_brand()
    copy = _copy_for_kind(kind, ctx)
    return {
        **brand,
        **copy,
        'member_name': ctx.get('NAME') or 'Member',
        'plan': ctx.get('PLAN') or '',
        'duration': ctx.get('DURATION') or '',
        'amount': ctx.get('AMOUNT') or '',
        'start': ctx.get('START') or '',
        'end': ctx.get('END') or '',
        'due_date': ctx.get('DUE_DATE') or ctx.get('END') or '',
        'invoice_attached': bool(invoice_attached),
    }


def _invoice_pdf_attachment(payment) -> tuple[str, bytes, str] | None:
    if payment is None or not getattr(payment, 'pk', None):
        return None
    try:
        from django.template.loader import render_to_string as rts
        from members.utils.invoice_pdf import invoice_html_to_pdf
        from members.views import _build_invoice_context

        member = payment.member
        invoice_data = _build_invoice_context(payment, 'issued')
        invoice_data['for_email'] = True
        invoice_data['show_comment'] = True
        invoice_data['hide_comment'] = False
        html = rts('members/invoice_email.html', invoice_data)
        pdf_bytes = invoice_html_to_pdf(html)
        reg = getattr(member, 'reg_no', None) or 'member'
        filename = f'Invoice_{reg}_{payment.pk:03d}.pdf'
        return (filename, pdf_bytes, 'application/pdf')
    except Exception:
        logger.exception('Auto-notify invoice PDF failed for payment=%s', getattr(payment, 'pk', None))
        return None


def send_member_notify_email(
    member,
    kind: str,
    *,
    context: dict[str, Any] | None = None,
    payment=None,
    membership=None,
) -> bool:
    """
    Send professional member email from domain From, CC gym inbox.
    Attaches invoice PDF for new/renew/upgrade when payment is present.
    """
    from django.core.mail import EmailMultiAlternatives
    from members.utils.mail import (
        _apply_anymail_tracking,
        _client_reply_to_list,
        client_email_ready,
        client_from_email,
        email_api_configured,
        get_client_connection,
        gym_cc_list,
    )
    from members.utils.member_sms import context_from_sale

    email = (getattr(member, 'email', None) or '').strip()
    if not email or '@' not in email:
        return False
    if not client_email_ready():
        return False

    ctx = context or context_from_sale(member, membership=membership, payment=payment)
    attach_invoice = (
        kind in (KIND_NEW, KIND_RENEW, KIND_UPGRADE, KIND_BALANCE) and payment is not None
    )
    attachment = _invoice_pdf_attachment(payment) if attach_invoice else None
    tpl_ctx = build_member_notify_context(kind, ctx, invoice_attached=bool(attachment))
    subject = tpl_ctx['subject_title']
    plain = render_to_string('emails/member_notify.txt', tpl_ctx).strip()
    html = render_to_string('emails/member_notify.html', tpl_ctx).strip()

    attachments = [attachment] if attachment else None


    to_list = [email]
    cc_list = gym_cc_list(to_list)
    try:
        from anymail.message import AnymailMessage
        msg_cls = AnymailMessage if email_api_configured() else EmailMultiAlternatives
    except ImportError:
        msg_cls = EmailMultiAlternatives

    email_msg = msg_cls(
        subject=subject,
        body=plain,
        from_email=client_from_email(),
        to=to_list,
        cc=cc_list,
        reply_to=_client_reply_to_list(),
        connection=get_client_connection(),
    )
    if html:
        email_msg.attach_alternative(html, 'text/html')
    for item in attachments or []:
        email_msg.attach(*item)
    email_msg = _apply_anymail_tracking(
        email_msg,
        tags=['member_notify', kind],
        metadata={'member_id': str(getattr(member, 'pk', '')), 'kind': kind},
    )
    # fail_silently=False so Resend/Anymail errors surface to MemberNotifyLog
    try:
        sent = email_msg.send(fail_silently=False)
    except Exception:
        logger.exception(
            'member notify email failed member=%s kind=%s to=%s from=%s',
            getattr(member, 'pk', None),
            kind,
            email,
            client_from_email(),
        )
        raise
    return bool(sent)
