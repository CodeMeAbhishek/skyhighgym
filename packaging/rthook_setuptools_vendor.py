"""
PyInstaller runtime hook — runs BEFORE pyi_rth_pkgres.

Fixes setuptools 71+/80+ vendoring issues with pkg_resources:
- Make setuptools._vendor importable (backports, jaraco, packaging, …)
- Alias appdirs → platformdirs when appdirs is not installed
"""
import os
import sys


def _ensure_setuptools_vendor_on_path():
    try:
        import setuptools  # noqa: F401
    except Exception:
        return
    vendor = os.path.join(os.path.dirname(setuptools.__file__), '_vendor')
    if os.path.isdir(vendor) and vendor not in sys.path:
        sys.path.insert(0, vendor)


def _alias_appdirs():
    if 'appdirs' in sys.modules:
        return
    try:
        import appdirs  # noqa: F401
        return
    except Exception:
        pass
    try:
        import platformdirs
        sys.modules['appdirs'] = platformdirs
    except Exception:
        pass


_ensure_setuptools_vendor_on_path()
_alias_appdirs()
