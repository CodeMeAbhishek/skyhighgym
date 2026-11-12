"""Mark file-download responses so the browser can clear busy UI."""

FILE_DOWNLOAD_COOKIE = 'vfg_file_download'


def mark_file_download(response, request=None):
    """Set a short-lived cookie when returning a Content-Disposition attachment."""
    secure = False
    if request is not None:
        secure = bool(getattr(request, 'is_secure', lambda: False)())
    response.set_cookie(
        FILE_DOWNLOAD_COOKIE,
        '1',
        max_age=120,
        samesite='Lax',
        path='/',
        secure=secure,
        httponly=False,
    )
    return response
