"""
Build script to package the Vision Fitness GYM Django application into a standalone executable.
This script uses PyInstaller to create a distributable package.

Usage:
    python build_exe.py

Output:
    dist/VisionFitnessGYM/ folder containing:
    - VisionFitnessGYM.exe (executable)
    - db.sqlite3 (database)
    - .env (credentials template)
    - All bundled dependencies
"""

import os
import sys
import shutil
import subprocess
from pathlib import Path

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
    print(f"{Colors.OKGREEN}✓ {text}{Colors.ENDC}")

def print_info(text):
    print(f"{Colors.OKCYAN}ℹ {text}{Colors.ENDC}")

def print_warning(text):
    print(f"{Colors.WARNING}⚠ {text}{Colors.ENDC}")

def print_error(text):
    print(f"{Colors.FAIL}✗ {text}{Colors.ENDC}")

def check_requirements():
    """Check if all required packages are installed."""
    print_header("Checking Requirements")
    
    # Map package names to their import names
    required_packages = {
        'PyInstaller': 'PyInstaller',
        'django': 'django',
        'openpyxl': 'openpyxl',
        'cryptography': 'cryptography'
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
        print_info("Install them with: pip install " + " ".join(missing_packages))
        return False
    
    print_success("All required packages are installed!")
    return True

def clean_build_directories():
    """Clean previous build artifacts."""
    print_header("Cleaning Build Directories")
    
    dirs_to_clean = ['build', 'dist', '__pycache__']
    files_to_clean = ['VisionFitnessGYM.spec']
    
    for dir_name in dirs_to_clean:
        if os.path.exists(dir_name):
            shutil.rmtree(dir_name)
            print_success(f"Removed {dir_name}/")
    
    for file_name in files_to_clean:
        if os.path.exists(file_name):
            os.remove(file_name)
            print_success(f"Removed {file_name}")
    
    print_success("Build directories cleaned!")

def run_collectstatic():
    """Run Django's collectstatic to ensure fresh assets in staticfiles."""
    print_header("Collecting Static Files")

    env = os.environ.copy()
    env.setdefault('DJANGO_SETTINGS_MODULE', 'gym_manager.settings')

    cmd = [sys.executable, 'manage.py', 'collectstatic', '--noinput']
    print_info(f"Command: {' '.join(cmd)}")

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

def run_pyinstaller():
    """Run PyInstaller to create the executable."""
    print_header("Running PyInstaller")
    
    # PyInstaller command with all necessary options
    pyinstaller_cmd = [
        sys.executable, '-m', 'PyInstaller',  # Use python -m PyInstaller instead of direct command
        '--name=VisionFitnessGYM',
        '--onedir',  # Create a folder with executable and dependencies
        '--console',  # Show console window for debugging (change to --windowed for production)
        '--icon=icon.ico',  # Vision Fitness GYM logo
        '--add-data', 'templates;templates',
        '--add-data', 'staticfiles;staticfiles',
        '--add-data', 'members/templates;members/templates',
        '--add-data', 'crm/templates;crm/templates',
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
        '--hidden-import', 'members',
        '--hidden-import', 'crm',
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
        '--collect-all', 'django',
        '--collect-all', 'django_filters',
        '--collect-all', 'openpyxl',
        '--noconfirm',
        'run_app.py'
    ]
    
    print_info(f"Command: {' '.join(pyinstaller_cmd)}")
    
    try:
        result = subprocess.run(pyinstaller_cmd, check=True, capture_output=True, text=True)
        print_success("PyInstaller build completed!")
        return True
    except subprocess.CalledProcessError as e:
        print_error(f"PyInstaller failed: {e}")
        print_error(f"Error output: {e.stderr}")
        return False

def copy_database():
    """Copy database file to dist folder using binary mode."""
    print_header("Copying Database File")
    
    db_source = 'db.sqlite3'
    db_dest = 'dist/VisionFitnessGYM/db.sqlite3'
    
    if os.path.exists(db_source):
        # Use binary mode to ensure no corruption during copy
        try:
            with open(db_source, 'rb') as src:
                with open(db_dest, 'wb') as dst:
                    dst.write(src.read())
            print_success(f"Copied {db_source} to dist/VisionFitnessGYM/")
            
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

def create_env_template():
    """Create .env in dist. If a real .env exists, copy it; always create .env.example."""
    print_header("Creating .env Template")
    
    env_template = """# Vision Fitness GYM Application Configuration
# ⚠️ IMPORTANT: Edit these values with your actual credentials
# This file is loaded at runtime - NO CREDENTIALS ARE HARDCODED IN THE APPLICATION

# Django Settings
SECRET_KEY=your-secret-key-here
DEBUG=False

# SMTP Email Configuration
# For Gmail: Enable 2FA and generate App Password at https://myaccount.google.com/apppasswords
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your-email@gmail.com
EMAIL_HOST_PASSWORD=your-app-password
DEFAULT_FROM_EMAIL=your-email@gmail.com

# Excel Export Password
EXCEL_PASSWORD=admin123

# Database Configuration (Optional - uses SQLite by default)
# DATABASE_URL=postgres://user:password@host:port/dbname

# Note: User accounts and admin emails are stored in the database,
# not in this .env file. Use the admin interface or management commands
# to manage user accounts.
"""
    
    env_dest_dir = 'dist/VisionFitnessGYM'
    os.makedirs(env_dest_dir, exist_ok=True)

    # If project has a real .env, copy it to dist as the active one
    project_env = '.env'
    dist_env = os.path.join(env_dest_dir, '.env')
    dist_env_example = os.path.join(env_dest_dir, '.env.example')

    if os.path.exists(project_env):
        shutil.copy2(project_env, dist_env)
        print_success("Copied your .env to dist/VisionFitnessGYM/.env")
    else:
        # If no .env present locally, generate a template as the active file
        with open(dist_env, 'w', encoding='utf-8') as f:
            f.write(env_template)
        print_success("Created .env template in dist/VisionFitnessGYM/")

    # Always provide an example file for reference
    with open(dist_env_example, 'w', encoding='utf-8') as f:
        f.write(env_template)
    print_success("Created/updated .env.example in dist/VisionFitnessGYM/")

def create_readme():
    """Create a README file with instructions."""
    print_header("Creating README")
    
    readme_content = """# Vision Fitness GYM Management System - Standalone Version

## 📦 Package Contents

- `VisionFitnessGYM.exe` - Main application executable
- `db.sqlite3` - Database file with your gym data
- `.env` - Configuration file with credentials
- `_internal/` - Application dependencies (DO NOT DELETE)

## 🚀 How to Run

1. **Configure Credentials**:
   - Open `.env` file in a text editor
   - Update your email credentials and other settings
   - Save the file

2. **Run Application**:
   - Double-click `VisionFitnessGYM.exe`
   - The application will automatically open in your default browser
   - Access URL: http://visionfitness:8000/ or http://127.0.0.1:8000/

3. **Login**:
   - Use your admin credentials to log in
   - If you don't have credentials, create a superuser (see below)

## 🔧 First-Time Setup

If this is a fresh installation:

1. Open Command Prompt in this folder
2. Run: `VisionFitnessGYM.exe createsuperuser`
3. Follow the prompts to create admin account
4. Run `VisionFitnessGYM.exe` to start the application

## 📧 Email Configuration

For email reminders to work:

1. Use Gmail or another SMTP service
2. For Gmail:
   - Enable 2-Factor Authentication
   - Generate an App Password at: https://myaccount.google.com/apppasswords
   - Use the App Password in `.env` file

## 🔒 Security Notes

- Keep your `.env` file secure - it contains sensitive credentials
- The database file contains all your gym data - back it up regularly
- Do not share your `EXCEL_PASSWORD` publicly

## 📁 Backup Your Data

**Important Files to Backup:**
- `db.sqlite3` - Your database
- `.env` - Your configuration

Recommended: Create regular backups of the entire folder.

## ⚙️ Advanced Usage

Run Django management commands:
```
VisionFitnessGYM.exe migrate          # Run database migrations
VisionFitnessGYM.exe createsuperuser  # Create admin user
VisionFitnessGYM.exe send_expiry_reminders  # Send membership reminders
```

## 🆘 Troubleshooting

**Application won't start:**
- Check if port 8000 is already in use
- Check `app.log` file for error details
- Ensure `.env` file is properly configured

**Database errors:**
- Ensure `db.sqlite3` is in the same folder as `VisionFitnessGYM.exe`
- Check file permissions
- Try running `VisionFitnessGYM.exe migrate`

**Email not working:**
- Verify SMTP credentials in `.env`
- For Gmail, ensure App Password is used (not regular password)
- Check firewall settings

## 📞 Support

For issues or questions, check `app.log` for detailed error messages.

## 📋 System Requirements

- Windows 7 or later
- 4GB RAM minimum (8GB recommended)
- 500MB free disk space
- Internet connection (for email features)

---

**Version**: 1.0
**Built**: """ + f"{Path.cwd()}" + """
"""
    
    readme_dest = 'dist/VisionFitnessGYM/README.txt'
    
    with open(readme_dest, 'w', encoding='utf-8') as f:
        f.write(readme_content)
    
    print_success("Created README.txt in dist/VisionFitnessGYM/")

def create_startup_script():
    """Skip creating startup batch file - not needed."""
    print_info("Skipping batch file creation (as requested)")
    return True

def finalize_package():
    """Final touches and verification."""
    print_header("Finalizing Package")
    
    dist_folder = Path('dist/VisionFitnessGYM')
    
    if not dist_folder.exists():
        print_error("Distribution folder not found!")
        return False
    
    # List all files
    print_info("Package contents:")
    for item in dist_folder.iterdir():
        if item.is_file():
            size = item.stat().st_size / (1024 * 1024)  # Convert to MB
            print(f"  📄 {item.name} ({size:.2f} MB)")
        elif item.is_dir():
            print(f"  📁 {item.name}/")
    
    # Calculate total size
    total_size = sum(f.stat().st_size for f in dist_folder.rglob('*') if f.is_file())
    total_size_mb = total_size / (1024 * 1024)
    
    print_success(f"\nTotal package size: {total_size_mb:.2f} MB")
    print_success(f"Package location: {dist_folder.absolute()}")
    
    return True

def main():
    """Main build process."""
    print_header("Vision Fitness GYM Application Packaging Tool")
    
    print_info("This script will package your Django application into a standalone executable.")
    print_info("The output will be in the dist/VisionFitnessGYM/ folder.\n")
    
    # Step 1: Check requirements
    if not check_requirements():
        print_error("\nBuild aborted due to missing requirements.")
        sys.exit(1)
    
    # Step 2: Clean previous builds
    clean_build_directories()

    # Step 3: Collect static files so new assets are bundled
    if not run_collectstatic():
        print_error("\nBuild aborted because collectstatic failed.")
        sys.exit(1)
    
    # Step 4: Run PyInstaller
    if not run_pyinstaller():
        print_error("\nBuild failed during PyInstaller execution.")
        sys.exit(1)
    
    # Step 4: Copy database
    copy_database()
    
    # Step 5: Create .env template
    create_env_template()
    
    # Step 6: Create README
    create_readme()
    
    # Step 7: Create startup script
    create_startup_script()
    
    # Step 8: Finalize
    if not finalize_package():
        print_error("\nPackage finalization failed.")
        sys.exit(1)
    
    # Success!
    print_header("Build Complete! 🎉")
    print_success("Your application has been successfully packaged!")
    print_info("\nNext steps:")
    print_info("1. Navigate to dist/VisionFitnessGYM/")
    print_info("2. Edit .env file with your credentials")
    print_info("3. Run VisionFitnessGYM.exe or Start_VisionFitnessGYM.bat")
    print_info("\nYou can distribute the entire dist/VisionFitnessGYM/ folder to your client.")
    print_info("Make sure to include:")
    print_info("  - VisionFitnessGYM.exe")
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
