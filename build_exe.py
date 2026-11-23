"""
Build script to package the Skyhigh Gym & Fitness (SHG) Django application into a standalone executable.
This script uses PyInstaller to create a distributable package.

Usage:
    python build_exe.py              # 64-bit package -> dist/SkyhighGym/
    python build_exe.py --arch x86   # 32-bit package -> dist/SkyhighGym32/
      (must run under a 32-bit Python; use build_exe_32bit.ps1)

Output:
    dist/SkyhighGym/ or dist/SkyhighGym32/ containing:
    - SkyhighGym.exe or SkyhighGym32.exe
    - db.sqlite3, .env, _internal/, etc.
"""

import argparse
import os
import struct
import sys
import shutil
import subprocess
from pathlib import Path

# Set in main() from --arch / SkyhighGym_ARCH
APP_NAME = "SkyhighGym"
DIST_DIR = Path("dist") / "SkyhighGym"
ARCH_LABEL = "64-bit (x64)"


def configure_arch(arch: str) -> None:
    """Configure package name/output for 64-bit or 32-bit builds."""
    global APP_NAME, DIST_DIR, ARCH_LABEL
    arch = (arch or "x64").lower().strip()
    bits = struct.calcsize("P") * 8

    if arch in ("x86", "32", "win32", "ia32"):
        if bits != 32:
            print(
                "ERROR: This interpreter is {}-bit, but --arch x86 requires 32-bit Python.\n"
                "Install Python 3.11 Windows installer (32-bit), then run:\n"
                "  .\\build_exe_32bit.ps1".format(bits),
                file=sys.stderr,
            )
            sys.exit(1)
        APP_NAME = "SkyhighGym32"
        DIST_DIR = Path("dist") / "SkyhighGym32"
        ARCH_LABEL = "32-bit (x86)"
    else:
        if bits != 64:
            print_warning(
                f"This interpreter is {bits}-bit. Default build expects 64-bit Python "
                "for 64-bit clients. Continuing anyway."
            )
        APP_NAME = "SkyhighGym"
        DIST_DIR = Path("dist") / "SkyhighGym"
        ARCH_LABEL = "64-bit (x64)"


# Colors for terminal output
class Colors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'

def print_header(text):
    print(f"\n{Colors.HEADER}{Colors.BOLD}{'='*60}{Colors.ENDC}")
    print(f"{Colors.HEADER}{Colors.BOLD}{text.center(60)}{Colors.ENDC}")
    print(f"{Colors.HEADER}{Colors.BOLD}{'='*60}{Colors.ENDC}\n")

def print_success(text):
    print(f"{Colors.OKGREEN}[OK] {text}{Colors.ENDC}")

def print_info(text):
    print(f"{Colors.OKCYAN}[i] {text}{Colors.ENDC}")

def print_warning(text):
    print(f"{Colors.WARNING}[!] {text}{Colors.ENDC}")

def print_error(text):
    print(f"{Colors.FAIL}[X] {text}{Colors.ENDC}")

def check_requirements():
    """Check if all required packages are installed."""
    print_header("Checking Requirements")
    
    # Map package names to their import names
    required_packages = {
        'PyInstaller': 'PyInstaller',
        'django': 'django',
        'openpyxl': 'openpyxl',
        'cryptography': 'cryptography',
        'email-validator': 'email_validator',
        'dnspython': 'dns',
    }
    missing_packages = []
    
    for display_name, import_name in required_packages.items():
        try:
            __import__(import_name)
            print_success(f"{display_name} is installed")
        except ImportError:
            missing_packages.append(display_name)
            print_error(f"{display_name} is NOT installed")
    
    if missing_packages:
        print_warning(f"\nMissing packages: {', '.join(missing_packages)}")
        print_info("Install them with: pip install -r requirements-exe.txt")
        print_info("Or: pip install " + " ".join(missing_packages))
        return False
    
    print_success("All required packages are installed!")
    return True

def clean_build_directories():
    """Clean previous build artifacts."""
    print_header("Cleaning Build Directories")
    import time

    def _force_remove(path: str) -> None:
        """Remove a path; if locked on Windows, rename it aside and continue."""
        if not os.path.exists(path):
            return
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            print_success(f"Removed {path}")
            return
        except PermissionError as e:
            print_warning(f"Could not delete {path} (in use): {e}")
        except OSError as e:
            print_warning(f"Could not delete {path}: {e}")

        stamp = time.strftime('%Y%m%d_%H%M%S')
        aside = f"{path}_old_{stamp}"
        try:
            os.rename(path, aside)
            print_warning(
                f"Renamed locked path to {aside}\n"
                f"  Close {APP_NAME}.exe / Explorer windows in that folder, then delete it later."
            )
        except OSError as e2:
            raise PermissionError(
                f"Cannot clean '{path}' — it is locked by another process.\n"
                f"Close {APP_NAME}.exe, stop any terminal running it, close File Explorer "
                f"windows open in {DIST_DIR}, then run build_exe.py again.\n"
                f"Details: {e2}"
            ) from e2

    _force_remove('build')
    # Only clear this arch's package output — leave the other arch / *_old_* alone
    _force_remove(str(DIST_DIR))
    _force_remove('__pycache__')

    print_success("Build directories cleaned!")

def run_collectstatic():
    """Run Django's collectstatic to ensure fresh assets in staticfiles."""
    print_header("Collecting Static Files")

    env = os.environ.copy()
    env.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')
    # Match EXE runtime: DEBUG=False + packaging storage (no Manifest).
    env['DEBUG'] = 'False'
    env['SkyhighGym_PACKAGING'] = '1'

    cmd = [sys.executable, 'manage.py', 'collectstatic', '--noinput', '--clear']
    print_info(f"Command: {' '.join(cmd)} (DEBUG=False, SkyhighGym_PACKAGING=1)")

    try:
        result = subprocess.run(cmd, check=True, capture_output=True, text=True, env=env)
        if result.stdout:
            print(result.stdout.strip())
        if result.stderr:
            print_warning(result.stderr.strip())
        print_success("collectstatic completed! Static assets are up to date.")
        return True
    except subprocess.CalledProcessError as e:
        print_error("collectstatic failed. See details below:")
        if e.stdout:
            print(e.stdout)
        if e.stderr:
            print_error(e.stderr)
        return False


def validate_packaged_app():
    """Fail the build if DEBUG=False + EXE static settings would 500 on login/static."""
    print_header("Validating Packaged App (DEBUG=False smoke test)")
    env = os.environ.copy()
    env['DJANGO_SETTINGS_MODULE'] = 'gym_manager.settings'
    env['DEBUG'] = 'False'
    env['SkyhighGym_PACKAGING'] = '1'
    script = str(Path('packaging') / 'validate_packaged_app.py')
    cmd = [sys.executable, script]
    print_info(f"Command: {' '.join(cmd)}")
    try:
        result = subprocess.run(cmd, check=False, capture_output=True, text=True, env=env)
        if result.stdout:
            print(result.stdout.strip())
        if result.stderr:
            # Django setup prints diagnostics to stdout; surface stderr too
            err = result.stderr.strip()
            if err:
                print_warning(err[-3000:] if len(err) > 3000 else err)
        if result.returncode != 0:
            print_error("Packaging validation failed. Fix static/templates before shipping.")
            return False
        print_success("Packaging validation passed.")
        return True
    except Exception as e:
        print_error(f"Packaging validation error: {e}")
        return False


def verify_dist_static_bundle():
    """Confirm the shipped _internal bundle has required static + PDF modules."""
    print_header("Verifying Dist Bundle (static + PDF)")
    static_root = DIST_DIR / '_internal' / 'staticfiles'
    required_static = [
        'favicon.ico',
        'notifications.css',
        'notifications.js',
        'shg_loaders.js',
        'img/skyhigh_logo.png',
    ]
    missing = []
    for rel in required_static:
        path = static_root / Path(rel)
        if not path.is_file():
            missing.append(f'static:{rel}')

    internal = DIST_DIR / '_internal'
    # reportlab may be a folder or nested; also accept barcode under reportlab tree
    pdf_markers = [
        internal / 'reportlab',
        internal / 'xhtml2pdf',
        internal / 'html5lib',
    ]
    for marker in pdf_markers:
        if not marker.exists():
            missing.append(f'module:{marker.name}')

    barcode = list(internal.rglob('code128.py')) if internal.exists() else []
    if not barcode:
        missing.append('module:reportlab.graphics.barcode.code128')

    if missing:
        print_error(f"Missing in {DIST_DIR / '_internal'}: {', '.join(missing)}")
        return False
    print_success(
        f"Dist bundle OK ({len(required_static)} static files + reportlab/xhtml2pdf/code128)"
    )
    return True


def force_debug_false_in_dist_env():
    """Ensure shipped .env cannot re-enable DEBUG=True on the client PC."""
    env_path = DIST_DIR / '.env'
    if not env_path.exists():
        return
    text = env_path.read_text(encoding='utf-8', errors='ignore')
    lines = text.splitlines()
    found = False
    out = []
    for line in lines:
        if line.strip().startswith('DEBUG='):
            out.append('DEBUG=False')
            found = True
        else:
            out.append(line)
    if not found:
        out.insert(0, 'DEBUG=False')
    env_path.write_text('\n'.join(out) + '\n', encoding='utf-8')
    print_success("Forced DEBUG=False in packaged .env")


def ensure_packaging_deps():
    """Install/upgrade packages that prevent EXE startup crashes with setuptools."""
    print_header("Ensuring Packaging Dependencies")
    pkgs = [
        'pyinstaller>=6.17.0',
        'appdirs',
        'platformdirs',
        'packaging',
        'setuptools>=71',
    ]
    cmd = [sys.executable, '-m', 'pip', 'install', '--upgrade', *pkgs]
    print_info(f"Command: {' '.join(cmd)}")
    try:
        subprocess.run(cmd, check=True)
        print_success("Packaging dependencies ready (PyInstaller 6.17+, appdirs, setuptools vendor).")
        return True
    except subprocess.CalledProcessError as e:
        print_error(f"Failed to install packaging deps: {e}")
        return False


def run_pyinstaller():
    """Run PyInstaller to create the executable."""
    print_header("Running PyInstaller")

    rthook = str(Path('packaging') / 'rthook_setuptools_vendor.py')
    
    # PyInstaller command with all necessary options
    pyinstaller_cmd = [
        sys.executable, '-m', 'PyInstaller',  # Use python -m PyInstaller instead of direct command
        f'--name={APP_NAME}',
        '--onedir',  # Create a folder with executable and dependencies
        '--console',  # Show console window for debugging (change to --windowed for production)
        '--icon=icon.ico',  # Skyhigh Gym & Fitness (SHG) logo
        '--runtime-hook', rthook,
        '--add-data', 'templates;templates',
        '--add-data', 'staticfiles;staticfiles',
        # Bundle full app packages (not templates alone). Template-only folders
        # shadow the PYZ modules and break Django AppConfig imports (members.apps).
        '--add-data', 'members;members',
        '--add-data', 'crm;crm',
        '--add-data', 'gym_manager;gym_manager',  # Explicitly add gym_manager folder
        '--hidden-import', 'django',
        '--hidden-import', 'django.contrib.admin',
        '--hidden-import', 'django.contrib.auth',
        '--hidden-import', 'django.contrib.contenttypes',
        '--hidden-import', 'django.contrib.sessions',
        '--hidden-import', 'django.contrib.messages',
        '--hidden-import', 'django.contrib.staticfiles',
        '--hidden-import', 'gym_manager',  # Add gym_manager module
        '--hidden-import', 'gym_manager.wsgi',  # Explicitly add wsgi
        '--hidden-import', 'gym_manager.settings',
        '--hidden-import', 'gym_manager.urls',
        '--hidden-import', 'gym_manager.brand',
        '--hidden-import', 'gym_manager.context_processors',
        '--hidden-import', 'members',
        '--hidden-import', 'members.apps',
        '--hidden-import', 'members.models',
        '--hidden-import', 'members.urls',
        '--hidden-import', 'members.views',
        '--hidden-import', 'members.signals',
        '--hidden-import', 'members.smtp_signals',
        '--hidden-import', 'members.enhanced_permissions',
        '--hidden-import', 'crm',
        '--hidden-import', 'crm.apps',
        '--hidden-import', 'crm.models',
        '--hidden-import', 'crm.urls',
        '--hidden-import', 'crm.views',
        '--hidden-import', 'crm.bootstrap',
        '--hidden-import', 'crm.signals',
        '--hidden-import', 'crm.utils.notify',
        '--hidden-import', 'openpyxl',
        '--hidden-import', 'cryptography',
        '--hidden-import', 'django_filters',
        '--hidden-import', 'dateutil',
        '--hidden-import', 'pyzipper',
        '--hidden-import', 'whitenoise',  # Add whitenoise for static files
        '--hidden-import', 'whitenoise.middleware',  # Add whitenoise middleware
        '--hidden-import', 'whitenoise.storage',  # Add whitenoise storage
        '--hidden-import', 'django_extensions',  # Django extensions
        '--hidden-import', 'sslserver',  # SSL server
        '--hidden-import', 'dj_database_url',  # Database URL parsing
        '--hidden-import', 'dotenv',  # Environment variables
        '--hidden-import', 'msoffcrypto',  # Office file encryption
        # setuptools / pkg_resources vendor stack (prevents backports/appdirs/jaraco crashes)
        '--hidden-import', 'pkg_resources',
        '--hidden-import', 'setuptools',
        '--hidden-import', 'appdirs',
        '--hidden-import', 'platformdirs',
        '--hidden-import', 'packaging',
        '--hidden-import', 'packaging.version',
        '--hidden-import', 'packaging.specifiers',
        '--hidden-import', 'packaging.requirements',
        '--hidden-import', 'packaging.tags',
        '--hidden-import', 'packaging.utils',
        '--hidden-import', 'backports',
        '--hidden-import', 'backports.tarfile',
        '--hidden-import', 'jaraco',
        '--hidden-import', 'jaraco.text',
        '--hidden-import', 'jaraco.functools',
        '--hidden-import', 'jaraco.context',
        '--hidden-import', 'jaraco.collections',
        '--hidden-import', 'more_itertools',
        '--hidden-import', 'importlib_metadata',
        '--hidden-import', 'zipp',
        '--hidden-import', 'tomli',
        '--hidden-import', 'autocommand',
        '--hidden-import', 'wheel',
        # PDF / invoice stack (xhtml2pdf pulls reportlab barcodes dynamically —
        # missing these causes EXE: "No module named 'reportlab.graphics.barcode.code128'")
        '--hidden-import', 'xhtml2pdf',
        '--hidden-import', 'xhtml2pdf.pisa',
        '--hidden-import', 'reportlab',
        '--hidden-import', 'reportlab.pdfgen',
        '--hidden-import', 'reportlab.pdfgen.canvas',
        '--hidden-import', 'reportlab.lib',
        '--hidden-import', 'reportlab.lib.utils',
        '--hidden-import', 'reportlab.pdfbase',
        '--hidden-import', 'reportlab.pdfbase.pdfmetrics',
        '--hidden-import', 'reportlab.graphics',
        '--hidden-import', 'reportlab.graphics.barcode',
        '--hidden-import', 'reportlab.graphics.barcode.code128',
        '--hidden-import', 'reportlab.graphics.barcode.code39',
        '--hidden-import', 'reportlab.graphics.barcode.code93',
        '--hidden-import', 'reportlab.graphics.barcode.common',
        '--hidden-import', 'reportlab.graphics.barcode.usps',
        '--hidden-import', 'reportlab.graphics.barcode.usps4s',
        '--hidden-import', 'reportlab.graphics.barcode.ecc200datamatrix',
        '--hidden-import', 'html5lib',
        '--hidden-import', 'PIL',
        '--hidden-import', 'PIL.Image',
        '--hidden-import', 'svglib',
        '--hidden-import', 'svglib.svglib',
        '--hidden-import', 'docx',
        # Soft email checks (lazy-imported in members.utils.email_validation)
        '--hidden-import', 'email_validator',
        '--hidden-import', 'dns',
        '--hidden-import', 'dns.resolver',
        # Resend (domain From for invoices) + AI plans — no Cloudinary for SHG
        '--hidden-import', 'anymail',
        '--hidden-import', 'anymail.backends.resend',
        '--hidden-import', 'groq',
        '--collect-all', 'anymail',
        '--collect-all', 'xhtml2pdf',
        '--collect-all', 'reportlab',
        '--collect-all', 'html5lib',
        '--collect-all', 'svglib',
        '--collect-all', 'PIL',
        '--collect-all', 'docx',
        '--collect-all', 'setuptools',
        '--collect-all', 'pkg_resources',
        '--collect-all', 'jaraco',
        '--collect-all', 'packaging',
        '--collect-all', 'django',
        '--collect-all', 'django_filters',
        '--collect-all', 'openpyxl',
        '--collect-all', 'email_validator',
        '--collect-all', 'dns',
        '--copy-metadata', 'setuptools',
        '--copy-metadata', 'django',
        '--noupx',  # UPX can break EXEs on some client PCs ("This app can't run on your PC")
        '--noconfirm',
        'run_app.py'
    ]
    
    print_info(f"Command: {' '.join(pyinstaller_cmd)}")
    
    try:
        result = subprocess.run(pyinstaller_cmd, check=True, capture_output=True, text=True)
        print_success("PyInstaller build completed!")
        if result.stderr:
            # PyInstaller writes progress to stderr
            print(result.stderr[-2000:] if len(result.stderr) > 2000 else result.stderr)
        return True
    except subprocess.CalledProcessError as e:
        print_error(f"PyInstaller failed: {e}")
        print_error(f"Error output: {e.stderr}")
        return False

def copy_database():
    """Copy database file to dist folder using binary mode."""
    print_header("Copying Database File")
    
    db_source = 'db.sqlite3'
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    db_dest = DIST_DIR / 'db.sqlite3'
    
    if os.path.exists(db_source):
        # Use binary mode to ensure no corruption during copy
        try:
            with open(db_source, 'rb') as src:
                with open(db_dest, 'wb') as dst:
                    dst.write(src.read())
            print_success(f"Copied {db_source} to {DIST_DIR}/")
            
            # Verify file sizes match
            src_size = os.path.getsize(db_source)
            dst_size = os.path.getsize(db_dest)
            if src_size == dst_size:
                print_success(f"Database copy verified ({src_size} bytes)")
            else:
                print_warning(f"Database size mismatch! Source: {src_size}, Dest: {dst_size}")
        except Exception as e:
            print_error(f"Failed to copy database: {e}")
            raise
    else:
        print_warning(f"Database file {db_source} not found. You'll need to add it manually.")


def copy_client_setup_guide():
    """Ensure client setup PDF exists and copy it into the packed folder."""
    print_header("Client Setup Guide PDF")

    pdf_source = Path('docs') / 'SHG_Client_Setup_Guide.pdf'
    generator = Path('scripts') / 'generate_client_setup_pdf.py'

    if generator.exists():
        try:
            subprocess.run([sys.executable, str(generator)], check=True)
            print_success("Generated/refreshed client setup PDF")
        except Exception as e:
            print_warning(f"Could not regenerate PDF ({e}); will use existing file if present.")

    if not pdf_source.exists():
        print_warning(f"Setup guide not found at {pdf_source}")
        return

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    dest = DIST_DIR / 'SHG_Client_Setup_Guide.pdf'
    shutil.copy2(pdf_source, dest)
    print_success(f"Copied setup guide to {dest}")

def create_env_template():
    """Create .env in dist. If a real .env exists, copy it; always create .env.example."""
    print_header("Creating .env Template")

    sample_path = Path('env.sample')
    if sample_path.exists():
        env_template = sample_path.read_text(encoding='utf-8')
    else:
        env_template = """# SHG Application Configuration
SECRET_KEY=your-secret-key-here
DEBUG=False
GYM_NAME=Skyhigh Gym & Fitness
GYM_SHORT_NAME=SHG
GYM_BRANCH=Sama
GYM_HOSTNAME=skyhighgym
GYM_LOGO_STATIC=img/skyhigh_logo.png
GYM_ADDRESS=SF-03, The Iconic, Opp. The Landmark, 30 Mtr Rd, Sama-Harni Link Rd, Vadodara, Gujarat 390022
GYM_CONTACT=+91 85111 49051 / +91 85111 55051
GYM_TAGLINE=Elevate Together
GYM_ACCENT_COLOR=#E53935
EXE_NAME=SkyhighGym
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=skyhigh.gymfitness@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
DEFAULT_FROM_EMAIL=skyhigh.gymfitness@gmail.com
ADMIN_EMAIL=skyhigh.gymfitness@gmail.com
STAFF_EMAIL=skyhigh.gymfitness@gmail.com
DEVELOPER_EMAIL=macwinproductions@gmail.com
LOGIN_NOTIFY_EMAIL=skyhigh.gymfitness@gmail.com
EXCEL_OTP_EMAIL=skyhigh.gymfitness@gmail.com
BACKUP_EMAIL=skyhigh.gymfitness@gmail.com
DEVELOPER_USERNAME=macwinadmin
DEVELOPER_PASSWORD=replace_me
DEVELOPER_ALT_USERNAME=macwinadmin@1812
DEVELOPER_STAFF_USERNAME=macwinstaff
DEVELOPER_STAFF_PASSWORD=replace_me
EXCEL_PASSWORD=replace_me
"""
    
    env_dest_dir = DIST_DIR
    os.makedirs(env_dest_dir, exist_ok=True)

    # If project has a real .env, copy it to dist as the active one
    project_env = '.env'
    dist_env = env_dest_dir / '.env'
    dist_env_example = env_dest_dir / '.env.example'

    if os.path.exists(project_env):
        shutil.copy2(project_env, dist_env)
        print_success(f"Copied your .env to {DIST_DIR}/.env")
    else:
        # If no .env present locally, generate a template as the active file
        with open(dist_env, 'w', encoding='utf-8') as f:
            f.write(env_template)
        print_success(f"Created .env template in {DIST_DIR}/")

    # Always provide an example file for reference
    with open(dist_env_example, 'w', encoding='utf-8') as f:
        f.write(env_template)
    print_success(f"Created/updated .env.example in {DIST_DIR}/")

def create_readme():
    """Create a README file with instructions."""
    print_header("Creating README")

    exe = f"{APP_NAME}.exe"
    folder = DIST_DIR.name
    bat = "Start_SkyhighGym.bat"

    readme_content = f"""# Skyhigh Gym & Fitness (SHG) Management System - Standalone Version

## Package Contents

- `{exe}` - Main application executable
- `db.sqlite3` - Database
- `SHG_Client_Setup_Guide.pdf` - Step-by-step setup on the client PC
- `.env` - Configuration file with credentials
- `_internal/` - Application dependencies (DO NOT DELETE)

## How to Run

1. Read **SHG_Client_Setup_Guide.pdf** first (recommended).

2. **Configure Credentials** (if needed):
   - Open `.env` file in a text editor
   - Ensure client Gmail App Password is set for invoices (`CLIENT_EMAIL_HOST_PASSWORD`)
   - Save the file

3. **Run Application**:
   - Double-click `{exe}` or `{bat}`
   - The application will automatically open in your default browser
   - Access URL: http://127.0.0.1:8000/ (or http://skyhighgym:8000/ if hosts is configured)

4. **Login / first-time setup**:
   - Complete Admin and Staff first-time setup with OTP emails
   - Developer account is for MacWin support only

## First-Time Setup

If this is a fresh installation:

1. Open Command Prompt in this folder
2. Run: `{exe} createsuperuser`
3. Follow the prompts to create admin account
4. Run `{exe}` to start the application

## Email Configuration

For email reminders to work:

1. Use Gmail or another SMTP service
2. For Gmail:
   - Enable 2-Factor Authentication
   - Generate an App Password at: https://myaccount.google.com/apppasswords
   - Use the App Password in `.env` file

## Security Notes

- Keep your `.env` file secure - it contains sensitive credentials
- The database file contains all your gym data - back it up regularly
- Do not share your `EXCEL_PASSWORD` publicly

## Backup Your Data

**Important Files to Backup:**
- `db.sqlite3` - Your database
- `.env` - Your configuration

Recommended: Create regular backups of the entire folder.

## Advanced Usage

Run Django management commands:
```
{exe} migrate          # Run database migrations
{exe} createsuperuser  # Create admin user
{exe} send_expiry_reminders  # Send membership reminders
```

## Troubleshooting

**"This app can't run on your PC":**
- This build is **Windows 10/11 {ARCH_LABEL} only**
- On the client PC: Settings → System → About → confirm **{ARCH_LABEL} operating system**
- Do NOT copy only `{exe}` — copy the **entire** `{folder}` folder (must include `_internal`)
- Extract the ZIP fully to a local folder (e.g. `C:\\{folder}`). Do not run from inside the ZIP / email preview
- Re-copy the package if the download was interrupted (corrupt EXE)

**Application won't start / console flashes:**
- Run `{bat}` instead of the EXE (keeps errors visible)
- Check if port 8000 is already in use
- Check `app.log` file for error details
- Ensure `.env` file is properly configured

**Database errors:**
- Ensure `db.sqlite3` is in the same folder as `{exe}`
- Check file permissions
- Try running `{exe} migrate`

**Email not working:**
- Verify SMTP credentials in `.env`
- For Gmail, ensure App Password is used (not regular password)
- Check firewall settings

## Support

For issues or questions, check `app.log` for detailed error messages.

## System Requirements

- **Windows 10 or Windows 11, {ARCH_LABEL}** — required
- 4GB RAM minimum (8GB recommended)
- ~1 GB free disk space for the app folder
- Internet connection (for email features)

---

**Version**: 1.0
**Architecture**: {ARCH_LABEL}
**Built**: {Path.cwd()}
"""

    readme_dest = DIST_DIR / 'README.txt'
    with open(readme_dest, 'w', encoding='utf-8') as f:
        f.write(readme_content)
    print_success(f"Created README.txt in {DIST_DIR}/")


def create_startup_script():
    """Create a launcher .bat that keeps the console open on failure."""
    print_header("Creating Startup Script")
    bat_path = DIST_DIR / 'Start_SkyhighGym.bat'
    bat_content = f"""@echo off
cd /d "%~dp0"
echo Starting Skyhigh Gym ({ARCH_LABEL})...
echo.

if not exist "_internal\\python311.dll" (
  echo ERROR: _internal folder is missing or incomplete.
  echo Copy the ENTIRE {DIST_DIR.name} folder to this PC, not only {APP_NAME}.exe.
  echo.
  pause
  exit /b 1
)

{APP_NAME}.exe
echo.
echo Exit code: %ERRORLEVEL%
echo.
if exist app.log (
  echo ---- Last lines of app.log ----
  powershell -NoProfile -Command "Get-Content -Path 'app.log' -Tail 40"
  echo --------------------------------
)
echo.
pause
"""
    bat_path.write_text(bat_content, encoding='utf-8')
    print_success(f"Created {bat_path}")
    return True


def finalize_package():
    """Final touches and verification."""
    print_header("Finalizing Package")

    if not DIST_DIR.exists():
        print_error("Distribution folder not found!")
        return False

    print_info("Package contents:")
    for item in DIST_DIR.iterdir():
        if item.is_file():
            size = item.stat().st_size / (1024 * 1024)
            print(f"  {item.name} ({size:.2f} MB)")
        elif item.is_dir():
            print(f"  {item.name}/")

    total_size = sum(f.stat().st_size for f in DIST_DIR.rglob('*') if f.is_file())
    total_size_mb = total_size / (1024 * 1024)

    print_success(f"\nTotal package size: {total_size_mb:.2f} MB")
    print_success(f"Package location: {DIST_DIR.absolute()}")
    return True


def parse_args():
    parser = argparse.ArgumentParser(description='Package SHG as a standalone Windows EXE')
    parser.add_argument(
        '--arch',
        default=None,
        choices=['x64', 'x86', '64', '32'],
        help='Target architecture. Use x86 for 32-bit Windows clients (requires 32-bit Python).',
    )
    return parser.parse_args()


def main():
    """Main build process."""
    args = parse_args()
    arch = args.arch or os.environ.get('SkyhighGym_ARCH') or 'x64'
    configure_arch(arch)

    print_header("Skyhigh Gym & Fitness (SHG) Application Packaging Tool")
    print_info(f"Architecture: {ARCH_LABEL}")
    print_info(f"Output folder: {DIST_DIR}/\n")

    if not check_requirements():
        print_error("\nBuild aborted due to missing requirements.")
        sys.exit(1)

    if not ensure_packaging_deps():
        print_error("\nBuild aborted due to packaging dependency install failure.")
        sys.exit(1)

    clean_build_directories()

    if not run_collectstatic():
        print_error("\nBuild aborted because collectstatic failed.")
        sys.exit(1)

    if not validate_packaged_app():
        print_error("\nBuild aborted: packaged-app validation failed (would 500 on client).")
        sys.exit(1)

    if not run_pyinstaller():
        print_error("\nBuild failed during PyInstaller execution.")
        sys.exit(1)

    copy_database()
    copy_client_setup_guide()
    create_env_template()
    force_debug_false_in_dist_env()
    create_readme()
    create_startup_script()

    if not verify_dist_static_bundle():
        print_error("\nBuild aborted: dist static bundle incomplete.")
        sys.exit(1)

    if not finalize_package():
        print_error("\nPackage finalization failed.")
        sys.exit(1)

    print_header("Build Complete!")
    print_success("Your application has been successfully packaged!")
    print_info("\nNext steps:")
    print_info(f"1. Navigate to {DIST_DIR}/")
    print_info("2. Edit .env file with your credentials")
    print_info(f"3. Run {APP_NAME}.exe or Start_SkyhighGym.bat")
    print_info(f"\nDistribute the entire {DIST_DIR}/ folder to your client.")
    print_info(f"IMPORTANT: Client PC must be Windows 10/11 {ARCH_LABEL}.")
    print_info("Zip the whole folder (include _internal). Never send only the .exe.")
    print_info("Make sure to include:")
    print_info(f"  - {APP_NAME}.exe")
    print_info("  - Start_SkyhighGym.bat")
    print_info("  - db.sqlite3")
    print_info("  - .env (configured)")
    print_info("  - _internal/ folder")
    print_info("  - README.txt\n")

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print_error("\n\nBuild cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print_error(f"\n\nUnexpected error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
