"""
Central brand and notification configuration.
All client-specific values come from Django settings / environment variables.
"""

from django.conf import settings


def gym_name():
    return getattr(settings, 'GYM_NAME', 'Vision Fitness GYM')


def gym_short_name():
    return getattr(settings, 'GYM_SHORT_NAME', 'VFG')


def gym_branch():
    """Branch / location label (e.g. SAMA) for OTP and login alerts."""
    return (getattr(settings, 'GYM_BRANCH', '') or '').strip() or 'SAMA'


def gym_hostname():
    return getattr(settings, 'GYM_HOSTNAME', 'visionfitness')


def gym_logo_static():
    return getattr(settings, 'GYM_LOGO_STATIC', 'img/VFG.jpg')


def gym_signature_static():
    return getattr(settings, 'GYM_SIGNATURE_STATIC', 'img/authorized_signature.png')


def gym_address():
    return getattr(settings, 'GYM_ADDRESS', '')


def gym_gstin():
    return getattr(settings, 'GYM_GSTIN', '')


def gym_contact():
    return getattr(settings, 'GYM_CONTACT', '')


def gym_tagline():
    return getattr(settings, 'GYM_TAGLINE', 'Empowering your fitness journey')


def gym_accent_color():
    return getattr(settings, 'GYM_ACCENT_COLOR', '#FFC107')


def brand_context():
    """Template-ready brand dict."""
    gstin = gym_gstin()
    contact = gym_contact()
    contact_line_parts = []
    if gstin:
        contact_line_parts.append(f'GSTIN: {gstin}')
    if contact:
        contact_line_parts.append(f'Contact: {contact}')
    return {
        'name': gym_name(),
        'short_name': gym_short_name(),
        'branch': gym_branch(),
        'hostname': gym_hostname(),
        'logo': gym_logo_static(),
        'signature': gym_signature_static(),
        'address': gym_address(),
        'gstin': gstin,
        'contact': contact,
        'contact_line': ' | '.join(contact_line_parts),
        'tagline': gym_tagline(),
        'accent_color': gym_accent_color(),
    }


def split_email_list(value):
    """Parse comma/semicolon-separated emails from env."""
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [e.strip() for e in value if e and str(e).strip()]
    parts = []
    for chunk in str(value).replace(';', ',').split(','):
        email = chunk.strip()
        if email:
            parts.append(email)
    return parts


def admin_emails():
    return split_email_list(getattr(settings, 'ADMIN_EMAIL', ''))


def staff_emails():
    return split_email_list(getattr(settings, 'STAFF_EMAIL', ''))


def login_notify_emails():
    emails = split_email_list(getattr(settings, 'LOGIN_NOTIFY_EMAIL', ''))
    return emails or admin_emails()


def excel_otp_emails():
    emails = split_email_list(getattr(settings, 'EXCEL_OTP_EMAIL', ''))
    return emails or admin_emails()


def backup_emails():
    emails = split_email_list(getattr(settings, 'BACKUP_EMAIL', ''))
    return emails or admin_emails()


def developer_emails():
    return split_email_list(getattr(settings, 'DEVELOPER_EMAIL', 'macwinproductions@gmail.com'))


def developer_usernames():
    names = {
        u.strip().lower()
        for u in split_email_list(
            getattr(settings, 'SKIP_LOGIN_NOTIFY_USERNAMES', 'macwinadmin,macwinadmin@1812')
        )
        if u.strip()
    }
    developer_username = (getattr(settings, 'DEVELOPER_USERNAME', '') or '').strip().lower()
    if developer_username:
        names.add(developer_username)
    alt = (getattr(settings, 'DEVELOPER_ALT_USERNAME', '') or '').strip().lower()
    if alt:
        names.add(alt)
    staff_dev = (getattr(settings, 'DEVELOPER_STAFF_USERNAME', '') or '').strip().lower()
    if staff_dev:
        names.add(staff_dev)
    return names


def is_developer_account(user) -> bool:
    """True for MacWin developer accounts that must stay hidden from client UI."""
    if not user:
        return False
    cached = getattr(user, '_vfg_is_developer', None)
    if cached is not None:
        return cached

    email = (getattr(user, 'email', '') or '').strip().lower()
    username = (getattr(user, 'username', '') or '').strip().lower()
    if username in developer_usernames():
        user._vfg_is_developer = True
        return True
    if email and email in {e.lower() for e in developer_emails()}:
        user._vfg_is_developer = True
        return True
    try:
        from members.models import UserProfile
        try:
            profile = user.profile
        except UserProfile.DoesNotExist:
            profile = None
        except Exception:
            profile = UserProfile.objects.filter(user=user).first()
        if profile and profile.account_type == UserProfile.ACCOUNT_DEVELOPER:
            user._vfg_is_developer = True
            return True
        if profile and profile.skip_login_notifications and username in developer_usernames():
            user._vfg_is_developer = True
            return True
    except Exception:
        pass
    user._vfg_is_developer = False
    return False


def should_skip_login_notification(user):
    """Developer / MacWin accounts should not trigger login alerts."""
    if not user:
        return True
    if is_developer_account(user):
        return True
    try:
        if user.profile.skip_login_notifications:
            return True
    except Exception:
        pass
    return False
