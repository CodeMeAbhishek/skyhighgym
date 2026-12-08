"""
Central brand and notification configuration.
All client-specific values come from Django settings / environment variables,
with DB-backed GymProfileSettings / GymTaxSettings preferred when present.
"""

from django.conf import settings


def _gym_profile_settings():
    """Return GymProfileSettings singleton, or None if DB is not ready."""
    try:
        from members.models import GymProfileSettings
        return GymProfileSettings.load()
    except Exception:
        return None


def _profile_str(attr, env_default=''):
    """Prefer DB singleton once it exists (blank means intentionally cleared)."""
    obj = _gym_profile_settings()
    if obj is not None and obj.pk:
        return (getattr(obj, attr, None) or '').strip()
    return (env_default or '').strip()


def gym_name():
    return (
        _profile_str('name', getattr(settings, 'GYM_NAME', 'Skyhigh Gym & Fitness'))
        or (getattr(settings, 'GYM_NAME', '') or '').strip()
        or 'Skyhigh Gym & Fitness'
    )


def gym_short_name():
    return (
        _profile_str('short_name', getattr(settings, 'GYM_SHORT_NAME', 'SHG'))
        or (getattr(settings, 'GYM_SHORT_NAME', '') or '').strip()
        or 'SHG'
    )


def gym_branch():
    """Branch / location label (e.g. Sama) for OTP and login alerts."""
    return (
        _profile_str('branch', getattr(settings, 'GYM_BRANCH', '') or '')
        or (getattr(settings, 'GYM_BRANCH', '') or '').strip()
        or 'Sama'
    )


def gym_hostname():
    return getattr(settings, 'GYM_HOSTNAME', 'skyhighgym')


def gym_logo_static():
    return getattr(settings, 'GYM_LOGO_STATIC', 'img/skyhigh_logo.png')


def gym_logo_src():
    """Resolved URL for <img src> — Cloudinary / local upload preferred, else static."""
    try:
        from members.utils.gym_logo import gym_logo_display_url

        url = gym_logo_display_url()
        if url:
            return url
    except Exception:
        pass
    path = gym_logo_static()
    try:
        from django.templatetags.static import static
        return static(path)
    except Exception:
        return f'/static/{path.lstrip("/")}'


def gym_logo_is_uploaded():
    try:
        from members.utils.gym_logo import gym_has_custom_logo

        return gym_has_custom_logo()
    except Exception:
        obj = _gym_profile_settings()
        return bool(obj is not None and obj.logo)


def gym_signature_static():
    return getattr(settings, 'GYM_SIGNATURE_STATIC', '') or ''


def gym_address():
    return _profile_str('address', getattr(settings, 'GYM_ADDRESS', '') or '')


def gym_contact():
    return _profile_str('contact', getattr(settings, 'GYM_CONTACT', '') or '')


def gym_tagline():
    return (
        _profile_str('tagline', getattr(settings, 'GYM_TAGLINE', 'Elevate Together'))
        or (getattr(settings, 'GYM_TAGLINE', '') or '').strip()
        or 'Elevate Together'
    )


def gym_accent_color():
    return (
        _profile_str('accent_color', getattr(settings, 'GYM_ACCENT_COLOR', '#E53935'))
        or (getattr(settings, 'GYM_ACCENT_COLOR', '') or '').strip()
        or '#E53935'
    )


def _relative_luminance(hex_color: str) -> float:
    """Return WCAG relative luminance (0=black, 1=white) for a hex colour."""
    h = hex_color.lstrip('#')
    if len(h) == 3:
        h = ''.join(c * 2 for c in h)
    try:
        r, g, b = int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
    except (ValueError, IndexError):
        return 0.0
    def _lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def gym_accent_text_color() -> str:
    """Return #fff or #1a1a1a — whichever has better contrast on the accent bg."""
    try:
        lum = _relative_luminance(gym_accent_color())
        return '#1a1a1a' if lum > 0.179 else '#fff'
    except Exception:
        return '#fff'


def _gym_tax_settings():
    """Return GymTaxSettings singleton, or None if DB is not ready."""
    try:
        from members.models import GymTaxSettings
        return GymTaxSettings.load()
    except Exception:
        return None


def gym_gstin():
    obj = _gym_tax_settings()
    if obj is not None:
        value = (obj.gstin or '').strip()
        # Explicit blank in DB means hide GST; only fall back when row never seeded
        # and field is empty *and* we still want env — treat stored blank as intentional
        # after first load (load seeds from env). Empty string after save = hide.
        if value:
            return value
        # If the singleton exists and gstin was cleared/saved empty, do not re-read env
        # so UI can turn GST off without editing .env.
        if obj.pk:
            return ''
    return (getattr(settings, 'GYM_GSTIN', '') or '').strip()


def gym_sac_code():
    obj = _gym_tax_settings()
    if obj is not None:
        value = (obj.sac_code or '').strip()
        if value:
            return value
    return (getattr(settings, 'GYM_SAC_CODE', '999723') or '999723').strip() or '999723'


def gym_place_of_supply():
    obj = _gym_tax_settings()
    if obj is not None:
        value = (obj.place_of_supply or '').strip()
        if value:
            return value
    return (
        getattr(settings, 'GYM_PLACE_OF_SUPPLY', 'Gujarat') or 'Gujarat'
    ).strip() or 'Gujarat'


def brand_context():
    """Template-ready brand dict including all GymProfileSettings feature flags."""
    gstin = gym_gstin()
    contact = gym_contact()
    # CGST/SGST removed from product; GSTIN still prints on invoices when set.
    contact_line_parts = []
    if gstin:
        contact_line_parts.append(f'GSTIN: {gstin}')
    if contact:
        contact_line_parts.append(f'Contact: {contact}')
    ctx = {
        'name': gym_name(),
        'short_name': gym_short_name(),
        'branch': gym_branch(),
        'hostname': gym_hostname(),
        'logo': gym_logo_static(),
        'logo_src': gym_logo_src(),
        'logo_is_uploaded': gym_logo_is_uploaded(),
        'signature': gym_signature_static(),
        'address': gym_address(),
        'gstin': gstin,
        'sac_code': '',
        'place_of_supply': '',
        'contact': contact,
        'contact_line': ' | '.join(contact_line_parts),
        'tagline': gym_tagline(),
        'accent_color': gym_accent_color(),
        'accent_text_color': gym_accent_text_color(),
    }
    # Expose all GymProfileSettings feature flags so templates can use gym.allow_* etc.
    profile = _gym_profile_settings()
    if profile is not None:
        for field in profile._meta.get_fields():
            name = field.name
            if name in ctx or name in ('id', 'logo', 'logo_cloudinary_id'):
                continue
            try:
                ctx[name] = getattr(profile, name)
            except Exception:
                pass
    return ctx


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
