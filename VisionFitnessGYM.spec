# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.hooks import copy_metadata

datas = [('templates', 'templates'), ('staticfiles', 'staticfiles'), ('members', 'members'), ('crm', 'crm'), ('gym_manager', 'gym_manager')]
binaries = []
hiddenimports = ['django', 'django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles', 'gym_manager', 'gym_manager.wsgi', 'gym_manager.settings', 'gym_manager.urls', 'gym_manager.brand', 'gym_manager.context_processors', 'members', 'members.apps', 'members.models', 'members.urls', 'members.views', 'members.signals', 'members.smtp_signals', 'members.enhanced_permissions', 'crm', 'crm.apps', 'crm.models', 'crm.urls', 'crm.views', 'crm.bootstrap', 'crm.signals', 'crm.utils.notify', 'openpyxl', 'cryptography', 'django_filters', 'dateutil', 'pyzipper', 'whitenoise', 'whitenoise.middleware', 'whitenoise.storage', 'django_extensions', 'sslserver', 'dj_database_url', 'dotenv', 'msoffcrypto', 'pkg_resources', 'setuptools', 'appdirs', 'platformdirs', 'packaging', 'packaging.version', 'packaging.specifiers', 'packaging.requirements', 'packaging.tags', 'packaging.utils', 'backports', 'backports.tarfile', 'jaraco', 'jaraco.text', 'jaraco.functools', 'jaraco.context', 'jaraco.collections', 'more_itertools', 'importlib_metadata', 'zipp', 'tomli', 'autocommand', 'wheel', 'xhtml2pdf', 'xhtml2pdf.pisa', 'reportlab', 'reportlab.pdfgen', 'reportlab.pdfgen.canvas', 'reportlab.lib', 'reportlab.lib.utils', 'reportlab.pdfbase', 'reportlab.pdfbase.pdfmetrics', 'reportlab.graphics', 'reportlab.graphics.barcode', 'reportlab.graphics.barcode.code128', 'reportlab.graphics.barcode.code39', 'reportlab.graphics.barcode.code93', 'reportlab.graphics.barcode.common', 'reportlab.graphics.barcode.usps', 'reportlab.graphics.barcode.usps4s', 'reportlab.graphics.barcode.ecc200datamatrix', 'html5lib', 'PIL', 'PIL.Image', 'svglib', 'svglib.svglib', 'docx', 'email_validator', 'dns', 'dns.resolver', 'anymail', 'anymail.backends.resend', 'groq']
datas += copy_metadata('setuptools')
datas += copy_metadata('django')
tmp_ret = collect_all('anymail')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('xhtml2pdf')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('reportlab')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('html5lib')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('svglib')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('PIL')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('docx')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('setuptools')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pkg_resources')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('jaraco')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('packaging')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('django')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('django_filters')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('openpyxl')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('email_validator')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('dns')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['run_app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=['packaging/rthook_setuptools_vendor.py'],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='VisionFitnessGYM',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='VisionFitnessGYM',
)
