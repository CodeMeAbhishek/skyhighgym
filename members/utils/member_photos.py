"""
Member photos: Cloudinary is the only storage. DB stores photo_cloudinary_id.
UI uses signed Cloudinary URLs (authenticated assets). No local MEDIA files.
"""
from __future__ import annotations

import io
import logging
import os
from typing import Optional, Tuple

from django.conf import settings
from django.core.files.base import ContentFile

logger = logging.getLogger(__name__)

MAX_PHOTO_EDGE = 800
JPEG_QUALITY = 85


def _normalized_cloudinary_url() -> str:
    url = (getattr(settings, 'CLOUDINARY_URL', '') or os.environ.get('CLOUDINARY_URL', '') or '').strip()
    # Render/env paste mistake: Value box contains "CLOUDINARY_URL=cloudinary://..."
    if url.upper().startswith('CLOUDINARY_URL='):
        url = url.split('=', 1)[1].strip()
    return url


def member_photos_enabled() -> bool:
    return bool(getattr(settings, 'MEMBER_PHOTOS_ENABLED', False))


def cloudinary_configured() -> bool:
    if not member_photos_enabled():
        return False
    url = _normalized_cloudinary_url()
    if url.startswith('cloudinary://'):
        return True
    return bool(
        getattr(settings, 'CLOUDINARY_CLOUD_NAME', '')
        and getattr(settings, 'CLOUDINARY_API_KEY', '')
        and getattr(settings, 'CLOUDINARY_API_SECRET', '')
    )


def _configure_cloudinary():
    import cloudinary

    url = _normalized_cloudinary_url()
    if url.startswith('cloudinary://'):
        os.environ['CLOUDINARY_URL'] = url
        cloudinary.config(secure=True)
        return

    cloudinary.config(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        secure=True,
    )


def resize_image_to_jpeg(uploaded_file, max_edge: int = MAX_PHOTO_EDGE) -> ContentFile:
    """Return a JPEG ContentFile resized to max_edge on the long side."""
    from PIL import Image, ImageOps

    uploaded_file.seek(0)
    image = Image.open(uploaded_file)
    image = ImageOps.exif_transpose(image)
    if image.mode not in ('RGB', 'L'):
        image = image.convert('RGB')
    elif image.mode == 'L':
        image = image.convert('RGB')

    image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, format='JPEG', quality=JPEG_QUALITY, optimize=True)
    buf.seek(0)
    name = getattr(uploaded_file, 'name', 'photo.jpg') or 'photo.jpg'
    if not name.lower().endswith(('.jpg', '.jpeg')):
        name = f"{name.rsplit('.', 1)[0]}.jpg"
    return ContentFile(buf.read(), name=name)


def build_photo_public_id(member) -> str:
    folder = (getattr(settings, 'CLOUDINARY_FOLDER', '') or 'skyhigh-gym/members/photos').strip('/')
    return f"{folder}/{member.reg_no}_{member.pk}"


def member_photo_display_url(member, width: int = 400, *, square: bool = False) -> Optional[str]:
    """Signed Cloudinary URL, or the stored file URL when Cloudinary is off."""
    if not member:
        return None
    public_id = (getattr(member, 'photo_cloudinary_id', None) or '').strip()
    if not public_id or not member_photos_enabled() or not cloudinary_configured():
        photo = getattr(member, 'photo', None)
        if photo:
            try:
                return photo.url
            except Exception:
                return None
        return None
    try:
        _configure_cloudinary()
        from cloudinary.utils import cloudinary_url

        opts = {
            'type': 'authenticated',
            'resource_type': 'image',
            'sign_url': True,
            'secure': True,
            'width': width,
            'quality': 'auto',
            'fetch_format': 'auto',
        }
        # Re-uploads overwrite the same public_id; the CDN ignores query strings,
        # so only a path version (/v<n>/) serves the new image right away.
        version = int(getattr(member, 'photo_version', 0) or 0)
        if version > 0:
            opts['version'] = version
        if square:
            opts.update({'height': width, 'crop': 'fill', 'gravity': 'auto'})
        else:
            opts.update({'crop': 'limit'})
        url, _ = cloudinary_url(public_id, **opts)
        return url
    except Exception:
        logger.exception('Failed to build Cloudinary URL for member %s', getattr(member, 'pk', None))
        return None


def upload_member_photo(member, file_obj) -> Optional[str]:
    """Upload file to Cloudinary as authenticated asset. Returns public_id or None."""
    if not cloudinary_configured():
        return None
    try:
        _configure_cloudinary()
        import cloudinary.uploader

        public_id = build_photo_public_id(member)
        if hasattr(file_obj, 'seek'):
            file_obj.seek(0)
        result = cloudinary.uploader.upload(
            file_obj,
            public_id=public_id,
            overwrite=True,
            resource_type='image',
            type='authenticated',
            invalidate=True,
        )
        return result.get('public_id') or public_id
    except Exception:
        logger.exception('Cloudinary upload failed for member %s', getattr(member, 'pk', None))
        return None


def delete_cloudinary_photo(public_id: str) -> bool:
    if not public_id or not cloudinary_configured():
        return False
    try:
        _configure_cloudinary()
        import cloudinary.uploader

        cloudinary.uploader.destroy(public_id, type='authenticated', invalidate=True)
        return True
    except Exception:
        logger.exception('Cloudinary delete failed for %s', public_id)
        return False


def _clear_local_photo_field(member) -> None:
    """Drop any legacy local ImageField file; photo lives only on Cloudinary."""
    if member.photo:
        try:
            member.photo.delete(save=False)
        except Exception:
            logger.exception('Failed clearing legacy local photo for member %s', member.pk)
        member.photo = None


def save_member_photo_from_upload(member, uploaded_file) -> Tuple[bool, Optional[str]]:
    """
    Upload to Cloudinary and store public_id on the member. No local file write.

    Returns (ok, error_or_warning_message).
    On failure: leaves existing photo_cloudinary_id unchanged.
    """
    if not cloudinary_configured():
        return False, (
            'Photo was not saved. Cloudinary is required — set CLOUDINARY_URL in .env '
            'and restart the app.'
        )

    try:
        jpeg = resize_image_to_jpeg(uploaded_file)
        jpeg_bytes = jpeg.read()
    except Exception:
        logger.exception('Failed to process member photo image')
        return False, 'Photo was not saved. The image could not be processed. Try another file.'

    cloud_id = upload_member_photo(member, io.BytesIO(jpeg_bytes))
    if not cloud_id:
        return False, (
            'Photo was not saved. Cloudinary upload failed. '
            'Check your internet connection and Cloudinary credentials, then try again.'
        )

    old_cloud_id = (member.photo_cloudinary_id or '').strip()
    _clear_local_photo_field(member)
    member.photo_cloudinary_id = cloud_id
    member.photo_version = int(getattr(member, 'photo_version', 0) or 0) + 1
    member.save(update_fields=['photo', 'photo_cloudinary_id', 'photo_version'])

    if old_cloud_id and old_cloud_id != cloud_id:
        delete_cloudinary_photo(old_cloud_id)

    return True, None


def clear_member_photo(member) -> Tuple[bool, Optional[str]]:
    """Remove Cloudinary asset and clear DB id. Returns (ok, warning_message)."""
    cloud_id = (member.photo_cloudinary_id or '').strip()
    warning = None

    if cloud_id:
        if not cloudinary_configured():
            warning = (
                'Photo cleared in the database, but Cloudinary is not configured — '
                'the cloud copy may still exist.'
            )
        elif not delete_cloudinary_photo(cloud_id):
            warning = (
                'Photo cleared in the database, but Cloudinary delete failed. '
                'The cloud copy may still exist — check internet and try again later.'
            )

    _clear_local_photo_field(member)
    member.photo_cloudinary_id = ''
    member.photo_version = int(getattr(member, 'photo_version', 0) or 0) + 1
    member.save(update_fields=['photo', 'photo_cloudinary_id', 'photo_version'])
    return True, warning


def decode_data_url_to_content_file(data_url: str) -> Optional[ContentFile]:
    """Decode a browser canvas data URL (data:image/jpeg;base64,...) to ContentFile."""
    import base64

    if not data_url or not data_url.startswith('data:image'):
        return None
    try:
        header, b64 = data_url.split(',', 1)
        raw = base64.b64decode(b64)
        ext = 'jpg'
        if 'png' in header:
            ext = 'png'
        return ContentFile(raw, name=f'capture.{ext}')
    except Exception:
        logger.exception('Failed to decode photo data URL')
        return None
