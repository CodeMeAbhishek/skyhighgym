"""
Employee media on Cloudinary: profile photos (image) and ID proof documents (raw/image).
Mirrors the member_photos pattern. Uses the same Cloudinary account, different folder.
"""
from __future__ import annotations

import io
import logging
import os
from typing import Optional, Tuple

from django.conf import settings

logger = logging.getLogger(__name__)

PHOTO_FOLDER = 'sky-high-gym/employees/photos'
PROOF_FOLDER = 'sky-high-gym/employees/id_proof'
MAX_PHOTO_EDGE = 800
JPEG_QUALITY = 85


def _cloudinary_configured() -> bool:
    from members.utils.member_photos import cloudinary_configured
    return cloudinary_configured()


def _configure_cloudinary():
    from members.utils.member_photos import _configure_cloudinary as _cfg
    _cfg()


# ── Photo ──────────────────────────────────────────────────────────────────────

def build_photo_public_id(employee) -> str:
    folder = getattr(settings, 'CLOUDINARY_FOLDER', '').strip('/') or 'sky-high-gym'
    return f"{folder}/employees/photos/emp_{employee.pk}"


def employee_photo_display_url(employee, width: int = 400) -> Optional[str]:
    """Signed Cloudinary URL for profile photo, or None."""
    if not employee:
        return None
    public_id = (getattr(employee, 'photo_cloudinary_id', None) or '').strip()
    if not public_id or not _cloudinary_configured():
        photo = getattr(employee, 'photo', None)
        if photo:
            try:
                return photo.url
            except Exception:
                return None
        return None
    try:
        _configure_cloudinary()
        from cloudinary.utils import cloudinary_url
        url, _ = cloudinary_url(
            public_id,
            type='authenticated',
            resource_type='image',
            sign_url=True,
            secure=True,
            width=width,
            height=width,
            crop='fill',
            gravity='auto',
            quality='auto',
            fetch_format='auto',
        )
        return url
    except Exception:
        logger.exception('Cloudinary URL build failed for employee %s photo', getattr(employee, 'pk', None))
        return None


def save_employee_photo(employee, uploaded_file) -> Tuple[bool, Optional[str]]:
    """Resize, upload to Cloudinary, store public_id. Returns (ok, error_msg)."""
    if not _cloudinary_configured():
        return False, 'Cloudinary not configured — photo not saved to cloud.'
    try:
        from members.utils.member_photos import resize_image_to_jpeg
        jpeg = resize_image_to_jpeg(uploaded_file, max_edge=MAX_PHOTO_EDGE)
        jpeg_bytes = jpeg.read()
    except Exception:
        logger.exception('Failed to process employee photo')
        return False, 'Image could not be processed. Try another file.'

    try:
        _configure_cloudinary()
        import cloudinary.uploader
        public_id = build_photo_public_id(employee)
        result = cloudinary.uploader.upload(
            io.BytesIO(jpeg_bytes),
            public_id=public_id,
            overwrite=True,
            resource_type='image',
            type='authenticated',
            invalidate=True,
        )
        cloud_id = result.get('public_id') or public_id
    except Exception:
        logger.exception('Cloudinary photo upload failed for employee %s', getattr(employee, 'pk', None))
        return False, 'Upload failed. Check Cloudinary credentials.'

    # Clear legacy local file
    if employee.photo:
        try:
            employee.photo.delete(save=False)
        except Exception:
            pass
        employee.photo = None

    old_id = (employee.photo_cloudinary_id or '').strip()
    employee.photo_cloudinary_id = cloud_id
    employee.save(update_fields=['photo', 'photo_cloudinary_id'])

    if old_id and old_id != cloud_id:
        _delete_cloudinary(old_id, 'image')

    return True, None


# ── ID proof ───────────────────────────────────────────────────────────────────

def build_proof_public_id(employee) -> str:
    folder = getattr(settings, 'CLOUDINARY_FOLDER', '').strip('/') or 'sky-high-gym'
    return f"{folder}/employees/id_proof/emp_{employee.pk}_proof"


def employee_proof_display_url(employee) -> Optional[str]:
    """Signed download URL for the ID proof, or None."""
    if not employee:
        return None
    public_id = (getattr(employee, 'id_proof_cloudinary_id', None) or '').strip()
    if not public_id or not _cloudinary_configured():
        proof = getattr(employee, 'id_proof', None)
        if proof:
            try:
                return proof.url
            except Exception:
                return None
        return None
    try:
        _configure_cloudinary()
        from cloudinary.utils import cloudinary_url
        # Use 'raw' resource type for documents; sign for private access
        url, _ = cloudinary_url(
            public_id,
            type='authenticated',
            resource_type='raw',
            sign_url=True,
            secure=True,
        )
        return url
    except Exception:
        logger.exception('Cloudinary URL build failed for employee %s id_proof', getattr(employee, 'pk', None))
        return None


def save_employee_proof(employee, uploaded_file) -> Tuple[bool, Optional[str]]:
    """Upload ID proof doc to Cloudinary (raw). Returns (ok, error_msg)."""
    if not _cloudinary_configured():
        return False, 'Cloudinary not configured — document not saved to cloud.'

    filename = getattr(uploaded_file, 'name', 'id_proof') or 'id_proof'
    try:
        _configure_cloudinary()
        import cloudinary.uploader
        public_id = build_proof_public_id(employee)
        uploaded_file.seek(0)
        result = cloudinary.uploader.upload(
            uploaded_file,
            public_id=public_id,
            overwrite=True,
            resource_type='auto',
            type='authenticated',
            invalidate=True,
        )
        cloud_id = result.get('public_id') or public_id
    except Exception:
        logger.exception('Cloudinary id_proof upload failed for employee %s', getattr(employee, 'pk', None))
        return False, 'Upload failed. Check Cloudinary credentials.'

    # Clear legacy local file
    if employee.id_proof:
        try:
            employee.id_proof.delete(save=False)
        except Exception:
            pass
        employee.id_proof = None

    old_id = (employee.id_proof_cloudinary_id or '').strip()
    employee.id_proof_cloudinary_id = cloud_id
    employee.id_proof_filename = filename
    employee.save(update_fields=['id_proof', 'id_proof_cloudinary_id', 'id_proof_filename'])

    if old_id and old_id != cloud_id:
        _delete_cloudinary(old_id, 'raw')

    return True, None


def _delete_cloudinary(public_id: str, resource_type: str = 'image') -> bool:
    if not public_id or not _cloudinary_configured():
        return False
    try:
        _configure_cloudinary()
        import cloudinary.uploader
        cloudinary.uploader.destroy(public_id, type='authenticated',
                                    resource_type=resource_type, invalidate=True)
        return True
    except Exception:
        logger.exception('Cloudinary delete failed for %s', public_id)
        return False
