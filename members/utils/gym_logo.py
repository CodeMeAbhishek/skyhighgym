"""Gym brand logo: Cloudinary on web (durable), local ImageField fallback for desk/EXE."""
from __future__ import annotations

import io
import logging
from typing import Optional, Tuple

from django.conf import settings

logger = logging.getLogger(__name__)

MAX_LOGO_EDGE = 800
JPEG_QUALITY = 90


def _cloudinary_configured() -> bool:
    from members.utils.member_photos import cloudinary_configured

    return cloudinary_configured()


def _configure_cloudinary():
    from members.utils.member_photos import _configure_cloudinary as _cfg

    _cfg()


def build_logo_public_id() -> str:
    folder = (getattr(settings, 'CLOUDINARY_FOLDER', '') or 'sky-high-gym').strip('/')
    # Brand asset — public delivery (login + invoice), not authenticated member media.
    return f'{folder}/gym/logo'


def gym_logo_cloudinary_id(profile=None) -> str:
    if profile is None:
        try:
            from members.models import GymProfileSettings

            profile = GymProfileSettings.load()
        except Exception:
            return ''
    return (getattr(profile, 'logo_cloudinary_id', None) or '').strip()


def gym_logo_display_url(profile=None, *, width: int = 240) -> Optional[str]:
    """Absolute URL for <img src>: Cloudinary → local media → None (caller uses static)."""
    if profile is None:
        try:
            from members.models import GymProfileSettings

            profile = GymProfileSettings.load()
        except Exception:
            profile = None
    if profile is None:
        return None

    public_id = gym_logo_cloudinary_id(profile)
    if public_id and _cloudinary_configured():
        try:
            _configure_cloudinary()
            from cloudinary.utils import cloudinary_url

            url, _ = cloudinary_url(
                public_id,
                resource_type='image',
                type='upload',
                secure=True,
                width=width,
                crop='limit',
                quality='auto',
                fetch_format='auto',
            )
            return url
        except Exception:
            logger.exception('Cloudinary URL build failed for gym logo')

    logo = getattr(profile, 'logo', None)
    if logo:
        try:
            return logo.url
        except Exception:
            return None
    return None


def gym_has_custom_logo(profile=None) -> bool:
    if profile is None:
        try:
            from members.models import GymProfileSettings

            profile = GymProfileSettings.load()
        except Exception:
            return False
    if not profile:
        return False
    return bool(gym_logo_cloudinary_id(profile) or getattr(profile, 'logo', None))


def save_gym_logo(profile, uploaded_file) -> Tuple[bool, Optional[str]]:
    """
    Store gym logo. Prefer Cloudinary when configured (Render-safe);
    otherwise keep ImageField for desk/EXE.
    Returns (ok, error_msg).
    """
    if _cloudinary_configured():
        try:
            from members.utils.member_photos import resize_image_to_jpeg

            jpeg = resize_image_to_jpeg(uploaded_file, max_edge=MAX_LOGO_EDGE)
            jpeg_bytes = jpeg.read()
        except Exception:
            logger.exception('Failed to process gym logo')
            return False, 'Image could not be processed. Try another file (PNG/JPG).'

        try:
            _configure_cloudinary()
            import cloudinary.uploader

            public_id = build_logo_public_id()
            result = cloudinary.uploader.upload(
                io.BytesIO(jpeg_bytes),
                public_id=public_id,
                overwrite=True,
                resource_type='image',
                type='upload',
                invalidate=True,
            )
            cloud_id = result.get('public_id') or public_id
        except Exception:
            logger.exception('Cloudinary gym logo upload failed')
            return False, 'Logo upload failed. Check Cloudinary credentials.'

        if profile.logo:
            try:
                profile.logo.delete(save=False)
            except Exception:
                pass
            profile.logo = None

        old_id = gym_logo_cloudinary_id(profile)
        profile.logo_cloudinary_id = cloud_id
        profile.save(update_fields=['logo', 'logo_cloudinary_id'])
        if old_id and old_id != cloud_id:
            _delete_cloudinary(old_id)
        return True, None

    # Desk / no Cloudinary: local media (OK next to EXE; ephemeral on Render).
    if getattr(settings, 'IS_ON_RENDER', False):
        return False, 'Cloudinary is required to save a gym logo on the web app.'
    try:
        if profile.logo:
            profile.logo.delete(save=False)
        profile.logo = uploaded_file
        profile.logo_cloudinary_id = ''
        profile.save(update_fields=['logo', 'logo_cloudinary_id'])
        return True, None
    except Exception:
        logger.exception('Local gym logo save failed')
        return False, 'Could not save logo file.'


def clear_gym_logo(profile) -> None:
    cloud_id = gym_logo_cloudinary_id(profile)
    if profile.logo:
        try:
            profile.logo.delete(save=False)
        except Exception:
            pass
        profile.logo = None
    profile.logo_cloudinary_id = ''
    profile.save(update_fields=['logo', 'logo_cloudinary_id'])
    if cloud_id:
        _delete_cloudinary(cloud_id)


def _delete_cloudinary(public_id: str) -> None:
    if not public_id or not _cloudinary_configured():
        return
    try:
        _configure_cloudinary()
        import cloudinary.uploader

        cloudinary.uploader.destroy(public_id, resource_type='image', invalidate=True)
    except Exception:
        logger.exception('Cloudinary delete failed for gym logo %s', public_id)


def gym_logo_bytes(profile=None, *, size: int = 120) -> Optional[bytes]:
    """PNG/JPEG bytes for PDF embedding (Cloudinary download or local/static file)."""
    from PIL import Image

    if profile is None:
        try:
            from members.models import GymProfileSettings

            profile = GymProfileSettings.load()
        except Exception:
            profile = None

    raw: Optional[bytes] = None

    public_id = gym_logo_cloudinary_id(profile) if profile else ''
    if public_id and _cloudinary_configured():
        try:
            import urllib.request

            url = gym_logo_display_url(profile, width=size * 2)
            if url:
                with urllib.request.urlopen(url, timeout=20) as resp:
                    raw = resp.read()
        except Exception:
            logger.exception('Failed to download gym logo from Cloudinary')

    if raw is None and profile is not None and getattr(profile, 'logo', None):
        try:
            profile.logo.open('rb')
            raw = profile.logo.read()
            profile.logo.close()
        except Exception:
            logger.exception('Failed to read local gym logo')

    if raw is None:
        return None

    try:
        img = Image.open(io.BytesIO(raw))
        img = img.convert('RGBA') if img.mode in ('P', 'RGBA') else img.convert('RGB')
        img.thumbnail((size, size), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return buf.getvalue()
    except Exception:
        logger.exception('Failed to resize gym logo for PDF')
        return None
