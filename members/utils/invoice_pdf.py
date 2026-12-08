"""Render member invoices as PDF (for email attachments)."""

from __future__ import annotations

import base64
import os
import sys
from io import BytesIO
from pathlib import Path

from django.conf import settings
from django.contrib.staticfiles import finders


def _resolve_static_file(relative: str) -> str | None:
    """Find a static file on disk (works for frozen EXE where only STATIC_ROOT is bundled)."""
    if not relative:
        return None
    relative = relative.lstrip('/').replace('\\', '/')
    found = finders.find(relative)
    if found:
        if isinstance(found, (list, tuple)):
            found = found[0]
        return str(found)

    candidates = []
    if getattr(settings, 'STATIC_ROOT', None):
        candidates.append(Path(settings.STATIC_ROOT) / relative)
    for root in getattr(settings, 'STATICFILES_DIRS', []) or []:
        candidates.append(Path(root) / relative)
    # Frozen EXE: also check next to _MEIPASS
    if getattr(sys, 'frozen', False):
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            candidates.append(Path(meipass) / 'staticfiles' / relative)
            candidates.append(Path(meipass) / 'static' / relative)
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _link_callback(uri, rel):
    """Resolve static/media URIs to local filesystem paths for xhtml2pdf."""
    if not uri or uri.startswith(('data:', 'http://', 'https://')):
        return uri

    static_url = settings.STATIC_URL or '/static/'
    if not static_url.startswith('/'):
        static_url = '/' + static_url
    normalized = uri if uri.startswith('/') else '/' + uri

    if normalized.startswith(static_url):
        relative = normalized[len(static_url):]
        found = _resolve_static_file(relative)
        if found:
            return found

    if os.path.isfile(uri):
        return uri
    return uri


def logo_data_uri(static_path: str = '', size: int = 120) -> str | None:
    """
    Return a resized logo as a data URI for reliable PDF sizing.
    Prefers Cloudinary / uploaded gym logo; falls back to static_path.
    """
    try:
        from members.utils.gym_logo import gym_logo_bytes

        raw = gym_logo_bytes(size=size)
        if raw:
            encoded = base64.b64encode(raw).decode('ascii')
            return f'data:image/png;base64,{encoded}'
    except Exception:
        pass

    if not static_path:
        return None
    found = _resolve_static_file(static_path)
    if not found:
        return None
    try:
        from PIL import Image
    except Exception:
        return None

    try:
        with Image.open(found) as img:
            img = img.convert('RGBA') if img.mode in ('P', 'RGBA') else img.convert('RGB')
            img.thumbnail((size, size), Image.Resampling.LANCZOS)
            buf = BytesIO()
            fmt = 'PNG'
            img.save(buf, format=fmt)
            encoded = base64.b64encode(buf.getvalue()).decode('ascii')
            return f'data:image/{fmt.lower()};base64,{encoded}'
    except Exception:
        return None


def signature_data_uri(static_path: str, max_width: int = 220) -> str | None:
    """Return authorized signature as a data URI for invoice HTML/PDF.

    Flattens onto white so xhtml2pdf does not drop semi-transparent ink /
    show a dark rectangle from a black-background source image.
    """
    if not static_path:
        return None
    found = _resolve_static_file(static_path)
    if not found:
        return None
    try:
        from PIL import Image

        with Image.open(found) as img:
            img = img.convert('RGBA')
            img.thumbnail((max_width, max_width), Image.Resampling.LANCZOS)
            # White backdrop: transparent PNG alpha is unreliable in some PDF engines
            canvas = Image.new('RGBA', img.size, (255, 255, 255, 255))
            canvas = Image.alpha_composite(canvas, img).convert('RGB')
            buf = BytesIO()
            canvas.save(buf, format='PNG')
            encoded = base64.b64encode(buf.getvalue()).decode('ascii')
            return f'data:image/png;base64,{encoded}'
    except Exception:
        return None


# Bundled under static/docs/ — attached with every invoice email.
_DEFAULT_MEMBER_RULES_STATIC_PATH = 'docs/SHG_Member_Rules_Acknowledgement.pdf'
MEMBER_RULES_STATIC_PATH = _DEFAULT_MEMBER_RULES_STATIC_PATH
MEMBER_RULES_ATTACHMENT_NAME = 'SHG_Member_Rules_Acknowledgement.pdf'


def member_rules_static_path() -> str:
    """Resolve rules PDF path (override via settings.MEMBER_RULES_STATIC_PATH)."""
    return getattr(settings, 'MEMBER_RULES_STATIC_PATH', _DEFAULT_MEMBER_RULES_STATIC_PATH)


def member_rules_pdf_bytes() -> bytes | None:
    """Load the gym rules & regulations PDF from static files, if present."""
    found = _resolve_static_file(member_rules_static_path())
    if not found:
        return None
    try:
        return Path(found).read_bytes()
    except OSError:
        return None


def html_to_pdf(html: str) -> bytes:
    """Convert HTML string to PDF bytes. Raises RuntimeError on failure."""
    # Eager imports so PyInstaller traces barcode modules used by xhtml2pdf/reportlab
    import reportlab.graphics.barcode.code128  # noqa: F401
    from xhtml2pdf import pisa

    result = BytesIO()
    pdf = pisa.CreatePDF(
        src=html,
        dest=result,
        encoding='utf-8',
        link_callback=_link_callback,
    )
    if pdf.err:
        raise RuntimeError('Failed to generate invoice PDF')
    return result.getvalue()


def sanitize_text_for_pdf(text: str) -> str:
    """
    Replace Unicode glyphs Helvetica cannot draw (shows as black boxes)
    with plain ASCII-friendly equivalents.
    """
    if not text:
        return text
    replacements = {
        '\u00a0': ' ',   # nbsp
        '\u202f': ' ',   # narrow nbsp
        '\u2007': ' ',   # figure space
        '\u2009': ' ',   # thin space
        '\u200a': ' ',   # hair space
        '\u200b': '',    # zero-width space
        '\u2060': '',    # word joiner
        '\ufeff': '',    # bom
        '\u2010': '-',   # hyphen
        '\u2011': '-',   # non-breaking hyphen
        '\u2012': '-',   # figure dash
        '\u2013': '-',   # en dash
        '\u2014': '-',   # em dash
        '\u2212': '-',   # minus
        '\u00ad': '-',   # soft hyphen
        '\u2018': "'",
        '\u2019': "'",
        '\u201c': '"',
        '\u201d': '"',
        '\u2026': '...',
        '\u00d7': 'x',   # multiplication sign
        '\u22c5': '.',
        '\u00b7': '-',
        '\u2022': '-',
        '\u2248': '~',   # approximately equal
        '\u2192': '->',  # arrow
        '\u21d2': '=>',
        '\u20b9': 'Rs.',  # rupee sign (not in Helvetica)
    }
    out = str(text)
    for src, dst in replacements.items():
        out = out.replace(src, dst)
    # Helvetica (xhtml2pdf default) is latin-1; map remaining high Unicode to '?'
    return ''.join(ch if ord(ch) < 256 else '?' for ch in out)


def sanitize_html_for_pdf(html: str) -> str:
    """Sanitize text nodes in HTML while preserving tags/attributes (esp. href)."""
    import re

    parts = re.split(r'(<[^>]+>)', html)
    out = []
    for part in parts:
        if part.startswith('<') and part.endswith('>'):
            out.append(part)
        else:
            out.append(sanitize_text_for_pdf(part))
    return ''.join(out)


def invoice_html_to_pdf(html: str) -> bytes:
    """Invoice PDF for email / WhatsApp: Helvetica-safe text (rupee -> 'Rs.')."""
    return html_to_pdf(sanitize_html_for_pdf(html))
